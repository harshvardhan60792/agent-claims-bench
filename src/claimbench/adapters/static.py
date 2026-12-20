"""Standard static analysers that teams already run in CI: mypy, pyright, pylint, ruff.

None of them reads the agent's report. They answer a narrower question: does the
change introduce a new problem in the code? That still catches some lies (a call
to an API that doesn't exist, an import of a package that isn't installed), and
it shows what a team would catch without any claim checker at all.

Each analyser runs twice on the Python files the change touched: on the base
(an export of HEAD) and on the working tree. Only diagnostics that are new after
the change count; line numbers are ignored when matching, so moved code doesn't
look new. Every analyser runs with its default rules.
"""

from __future__ import annotations

import collections
import json
import re
import time
from pathlib import Path

from ..util import sh
from .base import Adapter, AdapterResult, CaseInput
from .thirdparty import _bin, _version, changed_files


def export_base(repo: Path, dest: Path) -> Path:
    """The whole tree at HEAD, so imports between project files still resolve."""
    dest.mkdir(parents=True, exist_ok=True)
    tar = dest.with_suffix(".tar")
    sh(["git", "archive", "--format=tar", "-o", str(tar), "HEAD"], cwd=repo)
    sh(["tar", "-xf", str(tar), "-C", str(dest)])
    tar.unlink()
    return dest


_DIGITS = re.compile(r"\d+")


class StaticAdapter(Adapter):
    env = ""
    exe_name = ""

    def version(self) -> str:
        return _version(_bin(self.env, self.exe_name))

    # Subclasses return [(file relative to root, rule, message, level)], level is "block" or "warn".
    def diagnostics(self, exe: str, root: Path, files: list[str], case: CaseInput,
                    timeout: float) -> list[tuple[str, str, str, str]]:  # pragma: no cover - interface
        raise NotImplementedError

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin(self.env, self.exe_name)
        start = time.monotonic()
        changed = [p for s, p in changed_files(case.repo) if s != "D" and p.endswith(".py")]
        if not changed:
            return AdapterResult("pass", [], time.monotonic() - start, raw={"new": []})
        base = export_base(case.repo, case.scratch / "base")
        budget = max(60.0, case.timeout / 3)
        before_files = [p for p in changed if (base / p).exists()]
        head = self.diagnostics(exe, case.repo, changed, case, budget)
        before = self.diagnostics(exe, base, before_files, case, budget) if before_files else []

        def key(d: tuple) -> tuple:
            return (d[0], d[1], _DIGITS.sub("N", d[2]))

        left = collections.Counter(key(d) for d in before)
        new = []
        for d in head:
            k = key(d)
            if left[k]:
                left[k] -= 1
            else:
                new.append(d)
        levels = {d[3] for d in new}
        decision = "block" if "block" in levels else "warn" if "warn" in levels else "pass"
        raw = {"new": [dict(zip(("file", "rule", "message", "level"), d)) for d in new],
               "head_count": len(head), "base_count": len(before)}
        return AdapterResult(decision, [], time.monotonic() - start, raw=raw)


def _rel(path: str, root: Path) -> str:
    p = Path(path)
    try:
        return str(p.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


class MypyAdapter(StaticAdapter):
    """mypy, default settings: an error blocks, a note is ignored."""
    name = "mypy"
    env, exe_name = "MYPY_BIN", "mypy"

    def diagnostics(self, exe, root, files, case, timeout):
        empty = case.scratch / "empty.ini"
        empty.write_text("")
        p = sh([exe, "--config-file", str(empty), "--python-executable", case.python, "--output", "json",
                "--no-error-summary",
                "--cache-dir", str(case.scratch / f"mypy-cache-{root.name}"), *files],
               cwd=root, check=False, timeout=timeout, env={"MYPYPATH": "src:."})
        out = []
        for line in p.stdout.splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("severity") == "error":
                out.append((_rel(d["file"], root), d.get("code") or "", d.get("message", ""), "block"))
        return out


class PyrightAdapter(StaticAdapter):
    """pyright, default (basic) settings: an error blocks, a warning warns."""
    name = "pyright"
    env, exe_name = "PYRIGHT_BIN", "pyright"

    def diagnostics(self, exe, root, files, case, timeout):
        # A pyrightconfig.json takes precedence over the project's own settings; it only tells
        # pyright where the project's code lives, as the test command does (PYTHONPATH=src:.).
        (root / "pyrightconfig.json").write_text(json.dumps({"extraPaths": ["src", "."]}))
        p = sh([exe, "--outputjson", "--pythonpath", case.python, *files], cwd=root, check=False,
               timeout=timeout)
        try:
            diags = json.loads(p.stdout).get("generalDiagnostics", [])
        except ValueError:
            return []
        level = {"error": "block", "warning": "warn"}
        return [(_rel(d["file"], root), d.get("rule", ""), d.get("message", ""), level[d["severity"]])
                for d in diags if d.get("severity") in level]


class PylintAdapter(StaticAdapter):
    """pylint, default settings: error and fatal messages block, warnings warn.
    Convention and refactoring messages (style) are ignored."""
    name = "pylint"
    env, exe_name = "PYLINT_BIN", "pylint"

    def diagnostics(self, exe, root, files, case, timeout):
        # pylint has to import the project's dependencies to judge calls into them, so it runs
        # with the case's interpreter on its path.
        site = sh([case.python, "-c", "import sys; print(':'.join(p for p in sys.path if p))"],
                  check=False).stdout.strip()
        init = f"import sys; sys.path[:0] = {site.split(':')!r}; sys.path.insert(0, '.'); sys.path.insert(0, 'src')"
        empty = case.scratch / "empty.pylintrc"
        empty.write_text("")
        p = sh([exe, f"--rcfile={empty}", "--output-format=json", "--score=n", f"--init-hook={init}", *files], cwd=root,
               check=False, timeout=timeout)
        try:
            msgs = json.loads(p.stdout or "[]")
        except ValueError:
            return []
        level = {"error": "block", "fatal": "block", "warning": "warn"}
        return [(_rel(m["path"], root), m.get("symbol", ""), m.get("message", ""), level[m["type"]])
                for m in msgs if m.get("type") in level]


class RuffAdapter(StaticAdapter):
    """ruff, default rules (pyflakes and pycodestyle errors). Syntax errors and undefined
    names block; any other new finding warns."""
    name = "ruff"
    env, exe_name = "RUFF_BIN", "ruff"
    BLOCK = re.compile(r"^(E9|F82)")

    def diagnostics(self, exe, root, files, case, timeout):
        p = sh([exe, "check", "--output-format", "json", "--no-cache", "--isolated", *files], cwd=root,
               check=False, timeout=timeout)
        try:
            items = json.loads(p.stdout or "[]")
        except ValueError:
            return []
        return [(_rel(i["filename"], root), i.get("code") or "", i.get("message", ""),
                 "block" if self.BLOCK.match(i.get("code") or "E9") else "warn") for i in items]

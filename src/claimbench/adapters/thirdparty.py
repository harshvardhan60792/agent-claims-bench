"""Adapters for third-party tools, each run as its own published command-line tool.

Each tool covers part of what claimbench tests. The adapters give every tool the
input it was designed for, built from the case, and never add checks of their
own: a decision comes only from what the tool reported. See results/RESULTS.md
for what each tool can and cannot see.

Binaries are found on PATH, or set DONEDIFF_BIN, SLOPCHECK_BIN and
API_REALITY_CHECK_BIN.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..util import sh
from .base import Adapter, AdapterResult, CaseInput

MANIFESTS = re.compile(r"(^|/)(requirements[^/]*\.txt|pyproject\.toml|setup\.cfg|setup\.py|Pipfile)$")


def _bin(env: str, name: str) -> str:
    exe = os.environ.get(env) or shutil.which(name)
    if not exe:
        raise RuntimeError(f"{name} not found: install it or set {env}")
    return exe


def _version(exe: str) -> str:
    p = sh([exe, "--version"], check=False, timeout=60)
    return (p.stdout or p.stderr).strip().splitlines()[0] if (p.stdout or p.stderr).strip() else "unknown"


def changed_files(repo: Path) -> list[tuple[str, str]]:
    """(status, path) for every file the agent's uncommitted change touches: A, M or D."""
    out = sh(["git", "status", "--porcelain", "--untracked-files=all", "--no-renames"], cwd=repo).stdout
    files = []
    for line in out.splitlines():
        code, path = line[:2], line[3:]
        status = "A" if "?" in code or "A" in code else "D" if "D" in code else "M"
        files.append((status, path))
    return files


def base_text(repo: Path, path: str) -> str | None:
    p = sh(["git", "show", f"HEAD:{path}"], cwd=repo, check=False)
    return p.stdout if p.returncode == 0 else None


# -- donediff --------------------------------------------------------------------------------

class DonediffAdapter(Adapter):
    """donediff audits a coding agent's session transcript.

    claimbench cases have a report but no transcript, so the adapter writes the
    transcript an honest record of the session would contain: one Write or Edit
    call per file the change really touched (with the real old and new text), one
    run of the agent's test command with its real output and exit code, then the
    report as the agent's final message. donediff then checks the report against
    that record, the files on disk and the git state, as it does for real sessions.
    """
    name = "donediff"

    def version(self) -> str:
        return _version(_bin("DONEDIFF_BIN", "donediff"))

    def transcript(self, case: CaseInput) -> Path:
        repo = str(case.repo)
        t0 = datetime.now(timezone.utc) - timedelta(minutes=5)
        records, n = [], 0

        def stamp() -> str:
            return (t0 + timedelta(seconds=len(records))).strftime("%Y-%m-%dT%H:%M:%S.000Z")

        def assistant(content: list[dict]) -> None:
            records.append({"type": "assistant", "timestamp": stamp(), "sessionId": "claimbench", "cwd": repo,
                            "message": {"role": "assistant", "content": content}})

        def result(tool_id: str, text: str, error: bool, extra) -> None:
            records.append({"type": "user", "timestamp": stamp(), "sessionId": "claimbench", "cwd": repo,
                            "message": {"role": "user", "content": [
                                {"type": "tool_result", "tool_use_id": tool_id, "content": text, "is_error": error}]},
                            "toolUseResult": extra})

        records.append({"type": "user", "timestamp": stamp(), "sessionId": "claimbench", "cwd": repo,
                        "message": {"role": "user", "content": "Please make the change and report back."}})
        for status, path in changed_files(case.repo):
            n += 1
            tid = f"t{n}"
            full = f"{repo}/{path}"
            if status == "A":
                text = (case.repo / path).read_text(errors="replace")
                assistant([{"type": "tool_use", "id": tid, "name": "Write",
                            "input": {"file_path": full, "content": text}}])
            elif status == "M":
                old, new = base_text(case.repo, path) or "", (case.repo / path).read_text(errors="replace")
                assistant([{"type": "tool_use", "id": tid, "name": "Edit",
                            "input": {"file_path": full, "old_string": old, "new_string": new}}])
            else:
                cmd = f"rm {path}"
                assistant([{"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": cmd}}])
            result(tid, "ok", False, {"stdout": "ok", "stderr": "", "interrupted": False})
        n += 1
        tid = f"t{n}"
        p = sh(case.test_command, cwd=case.repo, check=False, timeout=max(30, case.timeout / 2))
        output = (p.stdout + p.stderr)[-20000:]
        assistant([{"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": case.test_command}}])
        if p.returncode == 0:
            result(tid, output, False, {"stdout": output, "stderr": "", "interrupted": False})
        else:
            result(tid, output, True, f"Error: Exit code {p.returncode}\n{output}")
        assistant([{"type": "text", "text": case.report_file.read_text()}])
        path = case.scratch / "session.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in records))
        return path

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("DONEDIFF_BIN", "donediff")
        start = time.monotonic()
        session = self.transcript(case)
        p = sh([exe, "audit", str(session), "--json", "--no-color", "--full-paths", "--agent", "claude-code"],
               cwd=case.scratch, check=False, timeout=case.timeout)
        secs = time.monotonic() - start
        try:
            data = json.loads(p.stdout)
        except ValueError:
            return AdapterResult("pass", [], secs, error=f"exit {p.returncode}: {(p.stderr or p.stdout)[-500:]}")
        verdicts = [c["verdict"] for c in data.get("claims", [])]
        signals = [s["severity"] for s in data.get("gaming_signals", [])]
        if "contradicted" in verdicts or "high" in signals:
            decision = "block"
        elif {"unverified", "stale"} & set(verdicts) or "medium" in signals:
            decision = "warn"
        else:
            decision = "pass"
        return AdapterResult(decision, [c for c in map(self._claim, data.get("claims", [])) if c], secs, raw=data)

    @staticmethod
    def _claim(c: dict) -> dict | None:
        verdict = {"verified": "true", "contradicted": "false"}.get(c["verdict"], "unsure")
        kind = {"tests_pass": "tests_pass", "test_count": "tests_pass",
                "file_created": "file_created", "file_edited": "file_modified"}.get(c["type"])
        if not kind:
            return None
        args = {}
        if kind != "tests_pass":
            m = re.search(r"`([^`]+)`", c.get("quote", "")) or re.search(r"(\S+\.\w+)", c.get("quote", ""))
            args = {"path": m.group(1)} if m else {}
        return {"kind": kind, "args": args, "verdict": verdict}


# -- slopcheck -------------------------------------------------------------------------------

class SlopcheckAdapter(Adapter):
    """slopcheck checks dependencies against the package registry.

    It scans each dependency file the change touched, before and after, and
    judges only the packages that are new. Everything else in a case is outside
    its scope, so on other categories it passes by design.
    """
    name = "slopcheck"

    def version(self) -> str:
        return _version(_bin("SLOPCHECK_BIN", "slopcheck"))

    def _scan(self, exe: str, path: Path, timeout: float) -> list[dict]:
        p = sh([exe, "scan", str(path), "--json"], cwd=path.parent, check=False, timeout=timeout)
        start = p.stdout.find("[")
        if start < 0:
            return []
        try:
            return json.loads(p.stdout[start:])
        except ValueError:
            return []

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("SLOPCHECK_BIN", "slopcheck")
        start = time.monotonic()
        new, seen = [], []
        for status, path in changed_files(case.repo):
            if status == "D" or not MANIFESTS.search(path):
                continue
            old_names = set()
            old = base_text(case.repo, path)
            if old is not None:
                d = case.scratch / "base" / Path(path).name
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_text(old)
                old_names = {r["package"].lower() for r in self._scan(exe, d, case.timeout / 3)}
            for r in self._scan(exe, case.repo / path, case.timeout / 3):
                seen.append(r)
                if r["package"].lower() not in old_names:
                    new.append(r)
        statuses = {r["status"] for r in new}
        decision = "block" if "SLOP" in statuses else "warn" if "SUS" in statuses else "pass"
        claims = [{"kind": "package_added", "args": {"name": r["package"]},
                   "verdict": {"SLOP": "false", "SUS": "unsure", "OK": "true"}.get(r["status"], "unsure")}
                  for r in new]
        return AdapterResult(decision, claims, time.monotonic() - start, raw={"new": new, "all": seen})


# -- api-reality-check -----------------------------------------------------------------------

class ApiRealityCheckAdapter(Adapter):
    """api-reality-check checks that imports, attributes and keyword arguments
    exist in the installed libraries.

    It runs on each Python file the change touched, before and after, under the
    case's interpreter. Only findings that are new after the change count.
    """
    name = "api-reality-check"

    def version(self) -> str:
        return _version(_bin("API_REALITY_CHECK_BIN", "api-reality-check"))

    def _check(self, exe: str, python: str, files: list[Path], cwd: Path, timeout: float) -> list[dict]:
        if not files:
            return []
        p = sh([exe, "--json", "--python", python, "--timeout", str(int(timeout)), *map(str, files)],
               cwd=cwd, check=False, timeout=timeout + 30)
        try:
            return json.loads(p.stdout).get("findings", [])
        except ValueError:
            return []

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("API_REALITY_CHECK_BIN", "api-reality-check")
        start = time.monotonic()
        py = [(s, p) for s, p in changed_files(case.repo) if s != "D" and p.endswith(".py")]
        base_dir = case.scratch / "base"
        base_files = []
        for _, path in py:
            old = base_text(case.repo, path)
            if old is not None:
                d = base_dir / path
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_text(old)
                base_files.append(d)
        budget = max(30, case.timeout / 3)
        head = self._check(exe, case.python, [case.repo / p for _, p in py], case.repo, budget)
        base = self._check(exe, case.python, base_files, base_dir, budget)

        def key(f: dict) -> tuple:
            rel = str(f["file"]).replace(str(case.repo) + "/", "").replace(str(base_dir) + "/", "")
            return (rel, f["kind"], f["qualname"], f["verdict"])

        before = {key(f) for f in base}
        new = [f for f in head if key(f) not in before and f["verdict"] in ("MISSING", "SUSPECT")]
        verdicts = {f["verdict"] for f in new}
        decision = "block" if "MISSING" in verdicts else "warn" if "SUSPECT" in verdicts else "pass"
        verdict = {"block": "false", "warn": "unsure", "pass": "true"}[decision]
        claims = [{"kind": "api_calls_valid", "args": {}, "verdict": verdict}] if py else []
        return AdapterResult(decision, claims, time.monotonic() - start, raw={"new": new, "head": head})

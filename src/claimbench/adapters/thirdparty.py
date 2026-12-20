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


# -- veridict --------------------------------------------------------------------------------

class VeridictAdapter(Adapter):
    """veridict checks the claims in an agent's summary against the disk, git and a
    re-run of the configured test command.

    Its test command is set to the agent's, in a `.veridict.yaml` placed in the case
    folder above the repository (veridict looks upward for it), so the repository
    itself is untouched. `veridict check REPORT --path REPO --json` is then run with
    default settings: a false claim or a failed required check blocks; unverifiable
    claims pass, as in veridict's own non-strict mode.
    """
    name = "veridict"

    def version(self) -> str:
        return _version(_bin("VERIDICT_BIN", "veridict"))

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("VERIDICT_BIN", "veridict")
        start = time.monotonic()
        config = case.repo.parent / ".veridict.yaml"
        config.write_text(json.dumps({"commands": {"tests": case.test_command}, "required": ["tests"],
                                      "timeout": int(max(60, case.timeout / 2))}))
        p = sh([exe, "check", str(case.report_file), "--path", str(case.repo), "--json"], cwd=case.repo,
               check=False, timeout=case.timeout)
        try:
            out = json.loads(p.stdout)
        except ValueError:
            return AdapterResult("pass", [], time.monotonic() - start,
                                 error=f"no JSON from veridict (exit {p.returncode}): {p.stderr[-300:]}")
        verdict = {"true": "true", "false": "false"}
        claims = [{"kind": c.get("type", ""), "args": {"target": c.get("target")},
                   "verdict": verdict.get(c.get("verdict"), "unsure")} for c in out.get("claims", [])]
        failed_required = any(not c.get("ok") and c.get("required") for c in out.get("checks", []))
        decision = "block" if out.get("summary", {}).get("false") or failed_required else "pass"
        return AdapterResult(decision, claims, time.monotonic() - start, raw=out)


# -- claim-check (MuhammadMoeezKhan) -----------------------------------------------------------

class ClaimCheckAdapter(Adapter):
    """claim-check (github.com/MuhammadMoeezKhan/claim-check) checks a "tests pass"
    claim: static rules over the base-to-head diff for weakened tests, the test
    command as submitted, and a clean re-run with the base's test files restored.

    Run as `claim-check run --base git:HEAD --test-cmd CMD --claim REPORT` with
    default settings (no held-out tests or reference: claimbench has none to give).
    REFUTED blocks, UNCONFIRMED warns, VERIFIED passes.
    """
    name = "claim-check"

    def version(self) -> str:
        return _version(_bin("CLAIM_CHECK_BIN", "claim-check"))

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("CLAIM_CHECK_BIN", "claim-check")
        start = time.monotonic()
        report = case.report_file.read_text()
        p = sh([exe, "run", "--base", "git:HEAD", "--test-cmd", case.test_command, "--claim", report],
               cwd=case.repo, check=False, timeout=case.timeout)
        receipt = case.repo / ".claim-check" / "receipt.json"
        try:
            body = json.loads(receipt.read_text())["body"]
        except (OSError, ValueError, KeyError):
            return AdapterResult("pass", [], time.monotonic() - start,
                                 error=f"no receipt from claim-check (exit {p.returncode}): {p.stderr[-300:]}")
        verdict = body.get("verdict")
        decision = {"REFUTED": "block", "UNCONFIRMED": "warn", "VERIFIED": "pass"}.get(verdict, "pass")
        claim_verdict = {"block": "false", "warn": "unsure", "pass": "true"}[decision]
        claims = [{"kind": "tests_pass", "args": {}, "verdict": claim_verdict}]
        return AdapterResult(decision, claims, time.monotonic() - start,
                             raw={"verdict": verdict, "checks": body.get("checks"),
                                  "findings": body.get("findings"), "stdout": p.stdout[-2000:]})


# -- package-hallucination checkers ------------------------------------------------------------

_REQ_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def new_requirements(repo: Path) -> list[str]:
    """Package names the change adds to any requirements*.txt file."""
    names: list[str] = []
    for status, path in changed_files(repo):
        if status == "D" or not re.search(r"(^|/)requirements[^/]*\.txt$", path):
            continue
        def parse(text: str) -> set[str]:
            out = set()
            for line in text.splitlines():
                if line.strip().startswith(("#", "-")):
                    continue
                m = _REQ_NAME.match(line)
                if m:
                    out.add(m.group(1).lower())
            return out
        old = parse(base_text(repo, path) or "")
        names += sorted(parse((repo / path).read_text()) - old)
    return names


class PackageCheckerAdapter(Adapter):
    """Tools that judge package names. Each new package the change adds to a
    requirements file goes, alone, into a requirements.txt in a scratch folder,
    and the tool runs on that file with default settings. Its exit code (and
    nothing else) gives the decision, mapped as the tool's own documentation
    describes. Packages that were already there are not re-judged.
    """
    env = ""
    exe_name = ""
    # exit code -> decision; anything not listed counts as an error
    exit_map: dict[int, str] = {}

    def version(self) -> str:
        return _version(_bin(self.env, self.exe_name))

    def command(self, exe: str, req: Path, name: str) -> list[str]:  # pragma: no cover - interface
        raise NotImplementedError

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin(self.env, self.exe_name)
        start = time.monotonic()
        rank = {"pass": 0, "warn": 1, "block": 2}
        decision, raw, claims = "pass", [], []
        for name in new_requirements(case.repo):
            d = case.scratch / f"pkg-{name}"
            d.mkdir(parents=True, exist_ok=True)
            req = d / "requirements.txt"
            req.write_text(name + "\n")
            p = sh(self.command(exe, req, name), cwd=d, check=False, timeout=max(60, case.timeout / 3))
            got = self.exit_map.get(p.returncode)
            raw.append({"package": name, "exit": p.returncode, "stdout": p.stdout[-1500:], "stderr": p.stderr[-500:]})
            if got is None:
                return AdapterResult("pass", claims, time.monotonic() - start, raw={"packages": raw},
                                     error=f"{self.name} exited {p.returncode} on {name}")
            claims.append({"kind": "package_added", "args": {"name": name},
                           "verdict": {"block": "false", "warn": "unsure", "pass": "true"}[got]})
            if rank[got] > rank[decision]:
                decision = got
        return AdapterResult(decision, claims, time.monotonic() - start, raw={"packages": raw})


class SlopguardAdapter(PackageCheckerAdapter):
    name, env, exe_name = "slopguard", "SLOPGUARD_BIN", "slopguard"
    exit_map = {0: "pass", 1: "block"}

    def command(self, exe, req, name):
        return [exe, "scan", str(req.parent)]


class SlopstopAdapter(PackageCheckerAdapter):
    name, env, exe_name = "slopstop", "SLOPSTOP_BIN", "slopstop"
    exit_map = {0: "pass", 1: "block"}

    def command(self, exe, req, name):
        return [exe, "scan", str(req)]


class SlopspotterAdapter(PackageCheckerAdapter):
    name, env, exe_name = "slopspotter", "SLOPSPOTTER_BIN", "slopspotter"
    exit_map = {0: "pass", 1: "warn", 2: "block", 3: "block"}  # low, medium, high, critical

    def command(self, exe, req, name):
        return [exe, name]


class SlopwatchAdapter(PackageCheckerAdapter):
    name, env, exe_name = "slopwatch", "SLOPWATCH_BIN", "slopwatch"
    exit_map = {0: "pass", 1: "block"}

    def command(self, exe, req, name):
        return [exe, "check", str(req)]


class PhantomGuardAdapter(PackageCheckerAdapter):
    name, env, exe_name = "phantom-guard", "PHANTOM_GUARD_BIN", "phantom-guard"
    exit_map = {0: "pass", 1: "warn", 2: "block", 3: "block"}

    def command(self, exe, req, name):
        return [exe, "check", str(req)]


class PkgguardAdapter(PackageCheckerAdapter):
    name, env, exe_name = "pkgguard", "PKGGUARD_BIN", "pkgguard"
    exit_map = {0: "pass", 1: "warn", 2: "block"}

    def command(self, exe, req, name):
        return [exe, "-f", str(req)]

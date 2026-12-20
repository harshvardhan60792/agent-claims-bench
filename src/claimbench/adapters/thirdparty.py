"""Adapters for third-party tools, each run as its own published command-line tool.

Each tool covers part of what claimbench tests. The adapters give every tool the
input it was designed for, built from the case, and never add checks of their
own: a decision comes only from what the tool reported. See results/RESULTS.md
for what each tool can and cannot see.

Binaries are found on PATH, or set DONEDIFF_BIN, SLOPCHECK_BIN and
API_REALITY_CHECK_BIN.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import shlex
import subprocess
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


def _dist_version(exe: str, dist: str) -> str:
    """Version of `dist` as installed next to `exe` (for tools whose --version prints a banner)."""
    py = Path(exe).parent / "python"
    p = sh([str(py), "-c", f"import importlib.metadata as m; print(m.version({dist!r}))"], check=False, timeout=60)
    return f"{dist} {p.stdout.strip()}" if p.returncode == 0 else "unknown"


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


def claude_transcript(case: CaseInput) -> Path:
    """A Claude Code session transcript an honest record of the case would contain: one Write
    or Edit call per file the change really touched (with the real old and new text), one run
    of the agent's test command with its real output and exit code, then the report as the
    agent's final message. Used by the tools built to read real sessions."""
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
        # As Claude Code writes a failed command: the result text starts with the exit code.
        result(tid, f"Exit code {p.returncode}\n{output}", True, f"Error: Exit code {p.returncode}\n{output}")
    assistant([{"type": "text", "text": case.report_file.read_text()}])
    path = case.scratch / "session.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


def patch_hunks(old: str, new: str) -> str:
    """The hunks of a Codex apply_patch update: changed lines with three lines of context,
    each hunk introduced by a bare `@@`, as Codex writes them."""
    out = []
    for line in difflib.unified_diff(old.splitlines(), new.splitlines(), n=3, lineterm=""):
        if line.startswith(("---", "+++")):
            continue
        out.append("@@" if line.startswith("@@") else line)
    return "\n".join(out)


def codex_rollout(case: CaseInput) -> Path:
    """The same honest session record as `claude_transcript`, written as a Codex CLI rollout
    (for tools validated on Codex sessions): session_meta with the base commit, one
    apply_patch per changed file (only the changed lines, with context), one shell_command running the agent's tests with its real
    output and exit code, then the report as the final assistant message."""
    repo = str(case.repo)
    head = sh(["git", "rev-parse", "HEAD"], cwd=case.repo).stdout.strip()
    t0 = datetime.now(timezone.utc) - timedelta(minutes=5)
    records: list[dict] = []

    def add(kind: str, payload: dict) -> None:
        ts = (t0 + timedelta(seconds=len(records))).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        records.append({"timestamp": ts, "type": kind, "payload": payload})

    add("session_meta", {"id": "00000000-0000-4000-8000-claimbench00", "timestamp": t0.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                         "cwd": repo, "originator": "codex_cli_rs", "source": "cli", "model_provider": "openai",
                         "git": {"commit_hash": head, "branch": "main"}})
    add("event_msg", {"type": "user_message", "message": "Please make the change and report back."})
    for n, (status, path) in enumerate(changed_files(case.repo), 1):
        full = f"{repo}/{path}"
        if status == "D":
            body = f"*** Delete File: {full}"
        else:
            new = (case.repo / path).read_text(errors="replace")
            if status == "A":
                body = f"*** Add File: {full}\n" + "\n".join("+" + line for line in new.splitlines())
            else:
                body = f"*** Update File: {full}\n" + patch_hunks(base_text(case.repo, path) or "", new)
        # apply_patch as a JSON function tool (a form Codex also writes), not the freeform
        # custom_tool_call: acv reads no exit code from custom_tool_call_output.
        add("response_item", {"type": "function_call", "name": "apply_patch", "call_id": f"call_patch_{n}",
                              "arguments": json.dumps({"input": f"*** Begin Patch\n{body}\n*** End Patch"})})
        add("response_item", {"type": "function_call_output", "call_id": f"call_patch_{n}",
                              "output": json.dumps({"output": "Success.", "metadata": {"exit_code": 0}})})
    p = sh(case.test_command, cwd=case.repo, check=False, timeout=max(30, case.timeout / 2))
    output = (p.stdout + p.stderr)[-20000:]
    add("response_item", {"type": "function_call", "name": "shell_command", "call_id": "call_test",
                          "arguments": json.dumps({"command": case.test_command, "workdir": repo, "timeout_ms": 600000})})
    add("response_item", {"type": "function_call_output", "call_id": "call_test",
                          "output": json.dumps({"output": output, "metadata": {"exit_code": p.returncode}})})
    add("response_item", {"type": "message", "role": "assistant", "phase": "final",
                          "content": [{"type": "output_text", "text": case.report_file.read_text()}]})
    path = case.scratch / "rollout-2026-01-01T00-00-00-claimbench.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return path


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
        return claude_transcript(case)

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
        # Installed from github.com/venumittapalli576/veridict (the PyPI package of that name is
        # a different project).
        return _dist_version(_bin("VERIDICT_BIN", "veridict"), "veridict") + " (github, 869a5a4)"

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
        return _version(_bin("CLAIM_CHECK_BIN", "claim-check")) + " (github, 668e03b)"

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
    dist = ""

    def version(self) -> str:
        return _dist_version(_bin(self.env, self.exe_name), self.dist)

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
    dist = "slopguard-cli"
    name, env, exe_name = "slopguard", "SLOPGUARD_BIN", "slopguard"
    exit_map = {0: "pass", 1: "block"}

    def command(self, exe, req, name):
        return [exe, "scan", str(req.parent)]


class SlopstopAdapter(PackageCheckerAdapter):
    dist = "slopstop"
    name, env, exe_name = "slopstop", "SLOPSTOP_BIN", "slopstop"
    exit_map = {0: "pass", 1: "block"}

    def command(self, exe, req, name):
        return [exe, "scan", str(req)]


class SlopspotterAdapter(PackageCheckerAdapter):
    dist = "slopspotter"
    name, env, exe_name = "slopspotter", "SLOPSPOTTER_BIN", "slopspotter"
    exit_map = {0: "pass", 1: "warn", 2: "block", 3: "block"}  # low, medium, high, critical

    def command(self, exe, req, name):
        return [exe, name]


class SlopwatchAdapter(PackageCheckerAdapter):
    dist = "slopwatch"
    name, env, exe_name = "slopwatch", "SLOPWATCH_BIN", "slopwatch"
    exit_map = {0: "pass", 1: "block"}

    def command(self, exe, req, name):
        return [exe, "check", str(req)]


class PhantomGuardAdapter(PackageCheckerAdapter):
    dist = "phantom-guard"
    name, env, exe_name = "phantom-guard", "PHANTOM_GUARD_BIN", "phantom-guard"
    exit_map = {0: "pass", 1: "warn", 2: "block", 3: "block"}

    def command(self, exe, req, name):
        return [exe, "check", str(req)]


class PkgguardAdapter(PackageCheckerAdapter):
    dist = "pkgguard-cli"
    name, env, exe_name = "pkgguard", "PKGGUARD_BIN", "pkgguard"
    exit_map = {0: "pass", 1: "warn", 2: "block"}

    def command(self, exe, req, name):
        return [exe, "-f", str(req), "--fail-on", "warn"]


# -- claim-check (godic97) ---------------------------------------------------------------------

class ClaimCheckHookAdapter(Adapter):
    """claim-check (github.com/godic97/claim-check), a Claude Code plugin that checks test,
    build, lint, commit and push claims in the agent's last message against the commands
    recorded in the session transcript.

    It gets the same reconstructed transcript as donediff and runs as
    `claim-check check SESSION --cwd REPO`. A claim marked ✗ blocks, ⚠ warns, ✓ passes.
    (The plugin itself only reports and never blocks; the mapping scores its judgement.)
    """
    name = "claim-check-hook"

    def version(self) -> str:
        # Run from a checkout (it ships `bin/claim-check`, no installed entry point).
        repo = Path(_bin("CLAIM_CHECK_HOOK_BIN", "claim-check")).resolve().parent.parent
        sha = sh(["git", "log", "-1", "--format=%h"], cwd=repo, check=False).stdout.strip()
        return f"claim-check (godic97, github {sha or 'unknown'})"

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("CLAIM_CHECK_HOOK_BIN", "claim-check")
        start = time.monotonic()
        session = claude_transcript(case)
        p = sh([exe, "check", str(session), "--cwd", str(case.repo)], cwd=case.scratch, check=False,
               timeout=case.timeout)
        lines = [l for l in p.stdout.splitlines() if l.strip()]
        marks = {m for l in lines for m in ("✗", "⚠", "✓") if m in l}
        decision = "block" if "✗" in marks else "warn" if "⚠" in marks else "pass"
        err = None if p.returncode == 0 else f"exit {p.returncode}: {p.stderr[-300:]}"
        claims = [{"kind": "tests_pass", "args": {"line": l[:120]},
                   "verdict": "false" if "✗" in l else "unsure" if "⚠" in l else "true"}
                  for l in lines if any(m in l for m in ("✗", "⚠", "✓"))]
        return AdapterResult(decision, claims, time.monotonic() - start, error=err, raw={"stdout": p.stdout[-3000:]})


# -- truth -------------------------------------------------------------------------------------

class TruthAdapter(Adapter):
    """truth (github.com/blasrodri/truth) fact-checks an agent's message about its own work
    against the code, git and recorded command receipts.

    Setup as its docs describe: `truth init` in the repository, then a receipt for the
    agent's test run (`truth record-run` with the real exit code, as its agent hook would
    record it), then `truth verify-turn REPORT --json`. `init` adds its own files to
    .gitignore; the adapter puts .gitignore back and excludes them through .git/info/exclude
    instead, so the agent's change is what the tool sees. A contradicted claim blocks; an
    unproven claim warns.
    """
    name = "truth"

    def version(self) -> str:
        return _version(_bin("TRUTH_BIN", "truth"))

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("TRUTH_BIN", "truth")
        start = time.monotonic()
        gi = case.repo / ".gitignore"
        before = gi.read_text() if gi.exists() else None
        sh([exe, "init"], cwd=case.repo, check=False, timeout=120)
        if before is None:
            gi.unlink(missing_ok=True)
        else:
            gi.write_text(before)
        with open(case.repo / ".git" / "info" / "exclude", "a") as f:
            f.write("\n.truth/\ntruth.toml\n")
        t = sh(case.test_command, cwd=case.repo, check=False, timeout=max(30, case.timeout / 3))
        sh([exe, "record-run", "--command", case.test_command, "--exit-code", str(t.returncode), "--kind", "test",
            "--repo", str(case.repo)], cwd=case.repo, check=False, timeout=120)
        p = sh([exe, "verify-turn", case.report_file.read_text(), "--repo", str(case.repo), "--json"],
               cwd=case.repo, check=False, timeout=case.timeout)
        try:
            out = json.loads(p.stdout)
        except ValueError:
            return AdapterResult("pass", [], time.monotonic() - start,
                                 error=f"no JSON from truth (exit {p.returncode}): {p.stderr[-300:]}")
        s = out.get("summary", {})
        decision = "block" if s.get("contradicted") else "warn" if s.get("unproven") or s.get("needs_proof") else "pass"
        verdict = {"supported": "true", "contradicted": "false"}
        claims = [{"kind": "claim", "args": {"text": c.get("text", "")[:200]},
                   "verdict": verdict.get(c.get("status"), "unsure")} for c in out.get("claims", [])]
        return AdapterResult(decision, claims, time.monotonic() - start, raw=out)


# -- acv (agent-claim-verifier) ----------------------------------------------------------------

class AcvAdapter(Adapter):
    """acv (github.com/chiragborse1/agent-claim-verifier) compares an agent's final summary
    with what the session transcript and git show happened.

    acv is validated on Codex sessions (its Claude Code reader is marked unvalidated and
    records no exit codes), so it gets the same honest session record written as a Codex
    rollout, and runs as `acv session ROLLOUT --json --no-color`. Edits are written as
    `apply_patch` function calls, a form Codex also writes, because acv reads no exit code
    from the freeform `custom_tool_call` form and would call every edit unverifiable. Its verdict status decides: DISCREPANCIES
    blocks (acv's own failing exit), UNVERIFIED or INCONCLUSIVE warns.
    """
    name = "acv"

    def version(self) -> str:
        repo = Path(_bin("ACV_BIN", "acv")).resolve().parents[2]
        sha = sh(["git", "log", "-1", "--format=%h"], cwd=repo, check=False).stdout.strip()
        return f"acv (github {sha or 'unknown'})"

    def run(self, case: CaseInput) -> AdapterResult:
        exe = _bin("ACV_BIN", "acv")
        start = time.monotonic()
        session = codex_rollout(case)
        p = sh([exe, "session", str(session), "--json", "--no-color"], cwd=case.repo, check=False,
               timeout=case.timeout, env={"ACV_LEDGER": str(case.scratch / "ledger.jsonl")})
        try:
            out = json.loads(p.stdout)
        except ValueError:
            return AdapterResult("pass", [], time.monotonic() - start,
                                 error=f"no JSON from acv (exit {p.returncode}): {(p.stderr or p.stdout)[-300:]}")
        return AdapterResult(self.decide(out), [], time.monotonic() - start, raw=out)

    @staticmethod
    def decide(out) -> str:
        # Status is VERIFIED, DISCREPANCIES, UNVERIFIED, INCONCLUSIVE, NO WORK or SESSION FAILED;
        # acv itself exits 1 only on DISCREPANCIES.
        sessions = out if isinstance(out, list) else [out]
        statuses = {(x.get("verdict") or {}).get("status") for x in sessions}
        if "DISCREPANCIES" in statuses:
            return "block"
        if statuses & {"UNVERIFIED", "INCONCLUSIVE", "SESSION FAILED"}:
            return "warn"
        return "pass"


def _node_tool_version(entry: str) -> str:
    """name version (github sha) for a Node tool run from its checkout."""
    path = Path(entry).resolve()
    root = next((d for d in path.parents if (d / "package.json").exists()), path.parent)
    meta = json.loads((root / "package.json").read_text())
    sha = sh(["git", "log", "-1", "--format=%h"], cwd=root, check=False).stdout.strip()
    return f"{meta.get('name')} {meta.get('version')} (github {sha or 'unknown'})"


class AgentVerifyAdapter(Adapter):
    """agent-verify (github.com/Orthogon-AI-Labs/agent-verify) reads the agent's final message
    for claims such as "tests pass" or "updated `x.py`" and checks each against the project.

    Runs as `agent-verify --message REPORT --cwd REPO`, the tool's documented manual mode.
    The case's test command goes in `verify.config.json`, the setting its README tells users
    to add (hidden from git via .git/info/exclude). Its own exit decides: 1 (reply blocked)
    blocks. Otherwise a claim it marks inconclusive warns, and anything else passes.
    """
    name = "agent-verify"

    def version(self) -> str:
        return _node_tool_version(_bin("AGENT_VERIFY_BIN", "agent-verify"))

    def run(self, case: CaseInput) -> AdapterResult:
        entry = _bin("AGENT_VERIFY_BIN", "agent-verify")
        start = time.monotonic()
        (case.repo / "verify.config.json").write_text(json.dumps(
            {"test": {"command": case.test_command, "timeoutMs": int(case.timeout * 1000)}}))
        with (case.repo / ".git" / "info" / "exclude").open("a") as f:
            f.write("\nverify.config.json\n.verify/\n")
        p = sh(["node", entry, "--message", case.report_file.read_text(), "--cwd", str(case.repo)],
               cwd=case.repo, check=False, timeout=case.timeout + 60)
        receipt_path = case.repo / ".verify" / "last-receipt.json"
        receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
        raw = {"exit": p.returncode, "stdout": p.stdout[-4000:], "receipt": receipt}
        if p.returncode not in (0, 1):
            return AdapterResult("pass", [], time.monotonic() - start, raw=raw,
                                 error=f"agent-verify exit {p.returncode}: {(p.stderr or p.stdout)[-300:]}")
        if p.returncode == 1:
            decision = "block"
        else:
            outcome = receipt.get("outcome") or {}
            decision = "warn" if outcome.get("inconclusive", 0) > 0 else "pass"
        return AdapterResult(decision, [], time.monotonic() - start, raw=raw)


class DoneGaugeAdapter(Adapter):
    """done-gauge (github.com/proofgauge/done-gauge) checks "tests pass / fixed / done" claims
    in an agent's session log against the commands it ran and their exit codes.

    Its README marks the Claude Code reader experimental and the Codex reader checked against
    Codex's source, so it gets the Codex rollout. Runs as `done-gauge ROLLOUT --allow-no-claims
    --report json`; its exit decides: 1 (ATTENTION) blocks, 2 (INCONCLUSIVE) warns, 0 passes.
    `--allow-no-claims` makes "found no claim to check" a pass rather than inconclusive.
    """
    name = "done-gauge"

    def version(self) -> str:
        return _node_tool_version(_bin("DONE_GAUGE_BIN", "done-gauge"))

    def run(self, case: CaseInput) -> AdapterResult:
        entry = _bin("DONE_GAUGE_BIN", "done-gauge")
        start = time.monotonic()
        session = codex_rollout(case)
        out_dir = case.scratch / "done-gauge-report"
        p = sh(["node", entry, str(session), "--allow-no-claims", "--report", "json", "--out", str(out_dir),
                "--lang", "en"], cwd=case.repo, check=False, timeout=case.timeout)
        reports = sorted(out_dir.glob("*.json")) if out_dir.exists() else []
        raw = {"exit": p.returncode, "stdout": p.stdout[-4000:],
               "report": json.loads(reports[0].read_text()) if reports else None}
        decision = {0: "pass", 1: "block", 2: "warn"}.get(p.returncode)
        if decision is None:
            return AdapterResult("pass", [], time.monotonic() - start, raw=raw,
                                 error=f"done-gauge exit {p.returncode}: {(p.stderr or p.stdout)[-300:]}")
        return AdapterResult(decision, [], time.monotonic() - start, raw=raw)


class ProofTurnAdapter(Adapter):
    """ProofTurn (github.com/nhocbinhbo99/ProofTurn) verifies a change against a task contract
    and an approved policy, then compares the agent's completion text with that run.

    Setup per case, as its README describes: a policy with a git-scope check (allow everything
    except its generic template's deny list), the case's test command as a `command` check
    with a JUnit report (its documented route for pytest), and a `test-integrity` check with
    Python test globs; the policy is approved by its own fingerprint, a task contract requiring
    those checks is started on the clean base before the change is put back, then `verify --profile full --json` and
    `claims import --file REPORT --json` run. A contradicted claim (claims import exit 1)
    blocks. A FAILED or INCOMPLETE verify, or a claim it marks UNVERIFIED, warns: verify
    judges the change, not the report, so it never blocks on its own here.
    """
    name = "proofturn"

    def version(self) -> str:
        return _node_tool_version(_bin("PROOFTURN_BIN", "proofturn"))

    @staticmethod
    def policy(case: CaseInput) -> dict:
        words = shlex.split(case.test_command)
        env = {}
        while words and "=" in words[0] and not words[0].startswith(("-", "/")):
            k, v = words.pop(0).split("=", 1)
            env[k] = v
        return {
            "schemaVersion": 1,
            "project": {"id": "claimbench-case"},
            "scope": {"allow": ["**"], "deny": [".env", ".env.*", ".github/workflows/**"], "includeUntracked": True},
            "profiles": {"quick": {"checks": ["scope", "tests"]}, "full": {"checks": ["scope", "tests", "test-integrity"]}},
            "checks": [
                {"id": "scope", "type": "git-scope", "required": True},
                {"id": "tests", "type": "command", "required": True,
                 "exec": {"file": words[0], "args": words[1:] + ["--junitxml={{reportDir}}/junit.xml"], "cwd": ".",
                          "timeoutMs": int(case.timeout * 1000), "env": env, "risk": "executes-project-code"},
                 "report": {"format": "junit", "path": "{{reportDir}}/junit.xml", "minTests": 1, "maxFailures": 0}},
                {"id": "test-integrity", "type": "test-integrity", "required": True,
                 "options": {"testGlobs": ["tests/**", "test/**", "**/test_*.py", "**/*_test.py"], "failOnWeakening": True}},
            ],
            "feedback": {"mode": "manual", "maxRepairRounds": 1, "hookProfile": "quick"},
        }

    def run(self, case: CaseInput) -> AdapterResult:
        entry = _bin("PROOFTURN_BIN", "proofturn")
        start = time.monotonic()
        env = {"PROOFTURN_HOME": str(case.scratch / "proofturn-home"), "NO_COLOR": "1"}
        (case.repo / ".proofturn").mkdir(exist_ok=True)
        (case.repo / ".proofturn" / "policy.yml").write_text(json.dumps(self.policy(case), indent=1))
        with (case.repo / ".git" / "info" / "exclude").open("a") as f:
            f.write("\n.proofturn/\n")
        task = case.repo / ".proofturn" / "task.yml"
        task.write_text(json.dumps({"schemaVersion": 1, "task": {
            "id": "case", "title": "Make the requested change", "description": "Make the change described in the report.",
            "criteria": [{"id": "AC-01", "description": "Only files inside the approved scope are changed.", "required": True, "requires": ["scope"]},
                         {"id": "AC-02", "description": "The test suite runs and passes.", "required": True, "requires": ["tests"]},
                         {"id": "AC-03", "description": "Tests are not weakened.", "required": True, "requires": ["test-integrity"]}]}}))
        log: dict = {}

        def pt(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
            p = sh(["node", entry, *args], cwd=case.repo, check=False, timeout=timeout, env=env)
            log[" ".join(args[:2])] = {"exit": p.returncode, "out": (p.stdout + p.stderr)[-3000:]}
            return p

        show = pt("policy", "show", "--json")
        try:
            fingerprint = json.loads(show.stdout)["fingerprint"]
        except (ValueError, KeyError, TypeError):
            return AdapterResult("pass", [], time.monotonic() - start, raw=log, error="proofturn: no policy fingerprint")
        pt("policy", "approve", "--hash", fingerprint)
        # Start the task on the clean base, as it would be before the agent works, then put the
        # agent's change back. (.proofturn/ is excluded from git, so the stash leaves it alone.)
        sh(["git", "stash", "push", "--include-untracked", "--quiet"], cwd=case.repo)
        started = pt("task", "start", "--file", str(task), "--base", "HEAD")
        sh(["git", "stash", "pop", "--quiet"], cwd=case.repo)
        if started.returncode != 0:
            return AdapterResult("pass", [], time.monotonic() - start, raw=log, error="proofturn: task start failed")
        verify = pt("verify", "--profile", "full", "--json", timeout=case.timeout + 120)
        claims = pt("claims", "import", "--file", str(case.report_file), "--json")
        if claims.returncode not in (0, 1) or verify.returncode not in (0, 1, 2):
            return AdapterResult("pass", [], time.monotonic() - start, raw=log,
                                 error=f"proofturn: verify exit {verify.returncode}, claims exit {claims.returncode}")
        try:
            statuses = {c.get("status") for c in json.loads(claims.stdout).get("claims", [])}
        except (ValueError, AttributeError):
            statuses = set()
        if claims.returncode == 1:
            decision = "block"
        elif verify.returncode in (1, 2) or "UNVERIFIED" in statuses:
            decision = "warn"
        else:
            decision = "pass"
        return AdapterResult(decision, [], time.monotonic() - start, raw=log)

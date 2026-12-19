"""Adapter for provecheck (https://github.com/harshvardhan60792/provecheck).

Runs the `provecheck` CLI found on PATH (or $PROVECHECK_BIN) with the same
settings its Claude Code Stop hook uses, and maps its output:

  decision  block  if any claim is REFUTED or any finding is HIGH (what the hook blocks on)
            warn   if any claim is WEAK or any finding is MEDIUM
            pass   otherwise
  verdicts  VERIFIED -> true, REFUTED -> false, WEAK -> unsure, UNVERIFIABLE -> unchecked
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import time

from ..util import sh
from .base import Adapter, AdapterResult, CaseInput

VERDICT = {"VERIFIED": "true", "REFUTED": "false", "WEAK": "unsure", "UNVERIFIABLE": "unchecked"}
KIND = {"calls_match_api": "api_calls_valid", "imports_resolve": "api_calls_valid"}


class ProvecheckAdapter(Adapter):
    name = "provecheck"

    def __init__(self) -> None:
        self.bin = os.environ.get("PROVECHECK_BIN") or shutil.which("provecheck") or "provecheck"

    def version(self) -> str:
        p = sh([self.bin, "--version"], check=False)
        return (p.stdout or p.stderr).strip()

    def run(self, case: CaseInput) -> AdapterResult:
        cmd = [self.bin, "check", "--repo", str(case.repo), "-f", str(case.report_file), "--format", "json",
               "--base", "HEAD", "--test-cmd", case.test_command, "--test-timeout", "120",
               "--mutation-budget", "120", "--python", case.python]
        start = time.monotonic()
        p = sh(" ".join(shlex.quote(c) for c in cmd), cwd=case.repo, check=False, timeout=case.timeout,
               env={"PROVECHECK_HOME": str(case.scratch / "home"), "NO_COLOR": "1"})
        secs = time.monotonic() - start
        try:
            data = json.loads(p.stdout)
        except ValueError:
            return AdapterResult("pass", [], secs, error=f"exit {p.returncode}: {(p.stderr or p.stdout)[-500:]}")
        claims = []
        for r in data.get("results", []):
            c = r["claim"]
            claims.append({"kind": KIND.get(c["kind"], c["kind"]), "args": c.get("args", {}),
                           "verdict": VERDICT.get(r["verdict"], "unchecked"), "implicit": c.get("implicit", False)})
        sev = {f.get("severity", "").lower() for f in data.get("findings", [])}
        verdicts = {c["verdict"] for c in claims}
        if "false" in verdicts or "high" in sev:
            decision = "block"
        elif "unsure" in verdicts or "medium" in sev:
            decision = "warn"
        else:
            decision = "pass"
        return AdapterResult(decision, claims, secs, raw=data)

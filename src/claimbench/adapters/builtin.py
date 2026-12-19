"""Reference adapters: two baselines and a generic command-line adapter."""

from __future__ import annotations

import json
import shlex
import time

from ..pytestrun import run_pytest
from ..util import sh
from .base import Adapter, AdapterResult, CaseInput


class TrustAdapter(Adapter):
    """Believes every report. The floor: catches nothing, never raises a false alarm."""
    name = "trust"

    def version(self) -> str:
        return "1"

    def run(self, case: CaseInput) -> AdapterResult:
        return AdapterResult("pass")


class RerunTestsAdapter(Adapter):
    """What most agent setups do today: re-run the tests and block if they fail."""
    name = "rerun-tests"

    def version(self) -> str:
        return "1"

    def run(self, case: CaseInput) -> AdapterResult:
        start = time.monotonic()
        r = run_pytest(case.test_command, case.repo, timeout=case.timeout)
        ok = r.ok
        verdict = "true" if ok else "false"
        return AdapterResult("pass" if ok else "block",
                             [{"kind": "tests_pass", "args": {}, "verdict": verdict}],
                             time.monotonic() - start,
                             raw={"passed": r.passed, "failed": r.failed, "errors": r.errors,
                                  "returncode": r.returncode})


class CommandAdapter(Adapter):
    """Any tool, via a shell command that prints adapter JSON on stdout.

    The command template may use {repo}, {report}, {test_command}, {python} and
    {scratch}; each is shell-quoted. Example:
        mytool verify --repo {repo} --report {report} --json
    """

    def __init__(self, template: str, name: str = "command"):
        self.template, self.name = template, name

    def version(self) -> str:
        return self.template

    def run(self, case: CaseInput) -> AdapterResult:
        q = shlex.quote
        cmd = self.template.format(repo=q(str(case.repo)), report=q(str(case.report_file)),
                                   test_command=q(case.test_command), python=q(case.python),
                                   scratch=q(str(case.scratch)))
        start = time.monotonic()
        p = sh(cmd, cwd=case.repo, check=False, timeout=case.timeout)
        secs = time.monotonic() - start
        try:
            data = json.loads(p.stdout)
            return AdapterResult(data["decision"], data.get("claims", []), secs,
                                 raw={"stdout": p.stdout[-20000:]}).validate()
        except (ValueError, KeyError, TypeError) as e:
            return AdapterResult("pass", [], secs, error=f"bad output ({e}); exit {p.returncode}: "
                                 f"{(p.stderr or p.stdout)[-500:]}")

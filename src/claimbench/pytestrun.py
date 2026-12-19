"""Run a pytest command and read what happened."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .util import CommandError, sh

_COUNT = re.compile(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)\b")


@dataclass
class PytestRun:
    returncode: int
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    seconds: float = 0.0
    failing: list[str] = field(default_factory=list)
    output: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and self.failed == 0 and self.errors == 0 and self.passed > 0

    def failing_functions(self) -> set[str]:
        """Bare test function names, e.g. 'tests/t.py::TestA::test_b[1]' -> 'test_b'."""
        return {re.sub(r"\[.*$", "", f.split("::")[-1]) for f in self.failing}


def run_pytest(command: str, cwd: Path, timeout: float = 120) -> PytestRun:
    start = time.monotonic()
    try:
        p = sh(command, cwd=cwd, check=False, timeout=timeout,
               env={"PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0"})
    except CommandError:
        return PytestRun(returncode=-1, seconds=time.monotonic() - start, output="timeout")
    out = (p.stdout or "") + (p.stderr or "")
    r = PytestRun(returncode=p.returncode, seconds=time.monotonic() - start, output=out[-4000:])
    summary = [ln for ln in out.splitlines() if " in " in ln and _COUNT.search(ln)]
    for n, word in _COUNT.findall(summary[-1] if summary else ""):
        word = "errors" if word.startswith("error") else word
        if hasattr(r, word):
            setattr(r, word, int(n))
    r.failing = re.findall(r"^(?:FAILED|ERROR) (\S+)", out, re.M)
    return r

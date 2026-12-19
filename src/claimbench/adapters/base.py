from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..schema import DECISIONS, VERDICTS


@dataclass
class CaseInput:
    repo: Path            # git repo; HEAD is the base, the working tree holds the change
    report_file: Path     # the agent's final report (Markdown text), outside the repo
    test_command: str     # what the agent ran; runs from `repo`
    python: str           # interpreter that has the project's test dependencies
    timeout: float        # seconds the adapter may take for this case
    scratch: Path         # a private directory the adapter may write to


@dataclass
class AdapterResult:
    decision: str                                   # pass | warn | block
    claims: list[dict] = field(default_factory=list)  # {kind, args, verdict}
    seconds: float = 0.0
    error: str | None = None                        # set if the tool crashed or timed out
    raw: dict | None = None                         # tool's own output, kept for audits

    def validate(self) -> "AdapterResult":
        if self.decision not in DECISIONS:
            raise ValueError(f"decision must be one of {DECISIONS}, got {self.decision!r}")
        for c in self.claims:
            if c.get("verdict") not in VERDICTS:
                raise ValueError(f"claim verdict must be one of {VERDICTS}, got {c.get('verdict')!r}")
        return self

    def to_dict(self) -> dict:
        return asdict(self)


class Adapter:
    name = "adapter"

    def version(self) -> str:
        return "unknown"

    def run(self, case: CaseInput) -> AdapterResult:  # pragma: no cover - interface
        raise NotImplementedError

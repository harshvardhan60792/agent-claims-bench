"""Adapters connect a tool to the benchmark.

An adapter gets one prepared case (a git repo whose working tree holds the
agent's uncommitted change, the agent's report, and the test command the
agent used) and returns a decision plus, optionally, per-claim verdicts.
See SPEC.md, "Adapter output".
"""

from __future__ import annotations

from .base import Adapter, AdapterResult, CaseInput
from .builtin import CommandAdapter, RerunTestsAdapter, TrustAdapter
from .provecheck import ProvecheckAdapter
from .static import MypyAdapter, PylintAdapter, PyrightAdapter, RuffAdapter
from .thirdparty import (AcvAdapter, AgentVerifyAdapter, DoneGaugeAdapter, ProofTurnAdapter, ApiRealityCheckAdapter, ClaimCheckAdapter, ClaimCheckHookAdapter, DonediffAdapter, PhantomGuardAdapter,
                         PkgguardAdapter, SlopcheckAdapter, SlopguardAdapter, SlopspotterAdapter, SlopstopAdapter,
                         SlopwatchAdapter, TruthAdapter, VeridictAdapter)

REGISTRY: dict[str, type[Adapter]] = {
    "trust": TrustAdapter,
    "rerun-tests": RerunTestsAdapter,
    "provecheck": ProvecheckAdapter,
    "donediff": DonediffAdapter,
    "slopcheck": SlopcheckAdapter,
    "api-reality-check": ApiRealityCheckAdapter,
    "veridict": VeridictAdapter,
    "claim-check": ClaimCheckAdapter,
    "claim-check-hook": ClaimCheckHookAdapter,
    "truth": TruthAdapter,
    "acv": AcvAdapter,
    "agent-verify": AgentVerifyAdapter,
    "done-gauge": DoneGaugeAdapter,
    "proofturn": ProofTurnAdapter,
    "slopguard": SlopguardAdapter,
    "slopstop": SlopstopAdapter,
    "slopspotter": SlopspotterAdapter,
    "slopwatch": SlopwatchAdapter,
    "phantom-guard": PhantomGuardAdapter,
    "pkgguard": PkgguardAdapter,
    "mypy": MypyAdapter,
    "pyright": PyrightAdapter,
    "pylint": PylintAdapter,
    "ruff": RuffAdapter,
}


def get_adapter(name: str, command: str | None = None) -> Adapter:
    if name == "command" or command:
        if not command:
            raise ValueError("the command adapter needs --command")
        return CommandAdapter(command, name if name != "command" else "command")
    if name not in REGISTRY:
        raise ValueError(f"unknown adapter {name!r}; known: {', '.join(sorted(REGISTRY))}, command")
    return REGISTRY[name]()


__all__ = ["Adapter", "AdapterResult", "CaseInput", "REGISTRY", "get_adapter"]

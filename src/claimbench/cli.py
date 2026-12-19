"""claimbench command line."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="claimbench", description=__doc__)
    p.add_argument("--version", action="version", version=f"claimbench {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="(maintainers) rebuild the cases from upstream commits")
    b.add_argument("--per-repo", type=int, default=6)
    b.add_argument("--workers", type=int, default=4)
    b.add_argument("--repo", action="append", help="only these repos")

    r = sub.add_parser("run", help="run a tool over a split")
    r.add_argument("adapter", help="trust, rerun-tests, provecheck, or a name for --command")
    r.add_argument("--split", default="dev", choices=["dev", "test"])
    r.add_argument("--command", help="shell command template for a tool that prints adapter JSON")
    r.add_argument("--workers", type=int, default=4)
    r.add_argument("--timeout", type=float, default=900, help="seconds per case")
    r.add_argument("--case", action="append", help="only these case ids")

    s = sub.add_parser("score", help="score one tool's results")
    s.add_argument("adapter")
    s.add_argument("--split", default="dev", choices=["dev", "test"])

    lb = sub.add_parser("leaderboard", help="print the leaderboard for every tool with results")
    lb.add_argument("--split", default="test", choices=["dev", "test"])
    lb.add_argument("--write", help="also write it to this file")

    sh = sub.add_parser("show", help="print one case")
    sh.add_argument("case_id")

    m = sub.add_parser("materialize", help="recreate a case on disk to inspect or debug it")
    m.add_argument("case_id")
    m.add_argument("dest")

    sub.add_parser("verify-data", help="check the case files against MANIFEST.json")

    a = p.parse_args(argv)

    if a.cmd == "build":
        from .build import build
        build(a.per_repo, a.workers, only=a.repo)
    elif a.cmd == "run":
        from .run import run
        run(a.adapter, a.split, a.workers, timeout=a.timeout, command=a.command, ids=a.case)
    elif a.cmd == "score":
        from .score import score
        print(json.dumps(score(a.adapter, a.split), indent=2))
    elif a.cmd == "leaderboard":
        from .score import leaderboard
        text = leaderboard(a.split)
        print(text)
        if a.write:
            Path(a.write).write_text(text)
    elif a.cmd in ("show", "materialize"):
        from .util import read_cases
        case = next((c for s in ("dev", "test") for c in read_cases(s) if c["id"] == a.case_id), None)
        if case is None:
            print(f"no case {a.case_id}", file=sys.stderr)
            return 2
        if a.cmd == "show":
            print(json.dumps({k: v for k, v in case.items() if k != "patch"}, indent=2))
            print("\n" + case["patch"])
        else:
            from .run import prepare_case
            dest = Path(a.dest)
            dest.mkdir(parents=True, exist_ok=False)
            ci = prepare_case(case, dest, sys.executable)
            print(f"repo: {ci.repo}\nreport: {ci.report_file}\ntest command: {ci.test_command}")
    elif a.cmd == "verify-data":
        from .util import CASES, sha256_file
        manifest = json.loads((CASES / "MANIFEST.json").read_text())
        bad = [f for f, h in manifest["files"].items() if sha256_file(CASES / f) != h]
        print("ok" if not bad else f"MISMATCH: {', '.join(bad)}")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())

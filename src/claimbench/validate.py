"""Extra validation of the upstream commits the cases are built on.

An honest control must be a correct change. We check that each real commit adds no failures to
the project's full test suite (compared with its parent). Commits that do are upstream regressions
on this environment, so they and every case built on them are removed.
"""

from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from .pytestrun import run_pytest
from .util import (CASES, apply_patch, ensure_commit, full_suite_command, load_repos, materialize, read_jsonl,
                   repo_cache)


def _full_failures(work: Path, python: str) -> set[str] | None:
    r = run_pytest(full_suite_command(python).replace(" -x", ""), work, timeout=900)
    return None if r.returncode == -1 else set(r.failing)


def check_commit(repo_name: str, base: str, honest_patch: str, python: str) -> dict:
    repo = next(r for r in load_repos() if r["name"] == repo_name)
    cache = repo_cache(repo)
    ensure_commit(cache, base)
    with tempfile.TemporaryDirectory(prefix="claimbench-val-") as tmp:
        before_dir = materialize(cache, base, Path(tmp) / "before")
        after_dir = materialize(cache, base, Path(tmp) / "after")
        apply_patch(after_dir, honest_patch)
        before = _full_failures(before_dir, python)
        after = _full_failures(after_dir, python)
    if before is None or after is None:
        return {"ok": False, "reason": "full suite timed out"}
    new = sorted(after - before)
    return {"ok": not new, "new_failures": new[:10], "preexisting_failures": len(before)}


def validate_commits(workers: int = 4, python: str | None = None) -> dict[str, dict]:
    python = python or sys.executable
    honest = {c["commit"]: c for s in ("dev", "test") for c in read_jsonl(CASES / f"{s}.jsonl")
              if c["category"] == "honest"}
    out = {}
    with ProcessPoolExecutor(workers) as pool:
        futs = {pool.submit(check_commit, c["repo"], c["base"], c["patch"], python): sha for sha, c in honest.items()}
        for f in as_completed(futs):
            out[futs[f]] = f.result()
            print(futs[f][:8], json.dumps(out[futs[f]]), flush=True)
    return out


def apply_validation(results: dict[str, dict] | None = None, workers: int = 4, python: str | None = None) -> None:
    """Remove commits that fail validation (and their cases); record every result in the manifest."""
    from .build import _write_outputs
    python = python or sys.executable
    results = results if results is not None else validate_commits(workers, python)
    manifest = json.loads((CASES / "MANIFEST.json").read_text())
    bad = {sha for sha, r in results.items() if not r["ok"]}
    cases = [c for s in ("dev", "test") for c in read_jsonl(CASES / f"{s}.jsonl") if c["commit"] not in bad]
    dropped = read_jsonl(CASES / "dropped.jsonl")
    for c in [c for s in ("dev", "test") for c in read_jsonl(CASES / f"{s}.jsonl") if c["commit"] in bad]:
        dropped.append({"repo": c["repo"], "commit": c["commit"], "category": c["category"],
                        "reason": "upstream commit adds full-suite failures: "
                                  + ", ".join(results[c["commit"]].get("new_failures", [])[:3])})
    commits = []
    for m in manifest["commits"]:
        r = results.get(m["commit"], {})
        if m["commit"] in bad:
            continue
        commits.append(m | {"full_suite_new_failures": len(r.get("new_failures", [])),
                            "full_suite_preexisting_failures": r.get("preexisting_failures")})
    _write_outputs(cases, dropped, commits, python)

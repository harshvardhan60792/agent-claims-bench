"""Run one adapter over a split, in parallel, resumably."""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .adapters import CaseInput, get_adapter
from .util import (CASES, RESULTS, apply_patch, ensure_commit, load_repos, materialize, read_cases,
                   read_jsonl, repo_cache, sh, sha256_file, test_command, write_jsonl)


def prepare_case(case: dict, dest: Path, python: str) -> CaseInput:
    """Recreate the case on disk: base commit checked out, agent's change uncommitted."""
    repo = next(r for r in load_repos() if r["name"] == case["repo"])
    cache = repo_cache(repo)
    ensure_commit(cache, case["base"])
    work = materialize(cache, case["base"], dest / "repo")
    apply_patch(work, case["patch"])
    report = dest / "REPORT.md"
    report.write_text(case["report"])
    scratch = dest / "scratch"
    scratch.mkdir()
    return CaseInput(work, report, test_command(case["tests"], python), python, 0, scratch)


def _run_case(adapter_name: str, command: str | None, case: dict, python: str, timeout: float) -> dict:
    adapter = get_adapter(adapter_name, command)
    with tempfile.TemporaryDirectory(prefix="claimbench-run-") as tmp:
        try:
            ci = prepare_case(case, Path(tmp), python)
            ci.timeout = timeout
            start = time.monotonic()
            try:
                res = adapter.run(ci).validate()
            except Exception as e:  # a crashing tool is a result, not a harness failure
                res = None
                err = f"{type(e).__name__}: {e}"
            out = res.to_dict() if res else {"decision": "pass", "claims": [], "error": err, "raw": None}
            out["seconds"] = round(out.get("seconds") or (time.monotonic() - start), 2)
        except Exception:
            out = {"decision": "pass", "claims": [], "seconds": 0, "raw": None,
                   "error": "harness: " + traceback.format_exc(limit=4)}
    out["id"] = case["id"]
    return out


def run(adapter_name: str, split: str = "dev", workers: int = 4, python: str | None = None,
        timeout: float = 900, command: str | None = None, ids: list[str] | None = None,
        out_name: str | None = None) -> Path:
    python = python or sys.executable
    adapter = get_adapter(adapter_name, command)
    name = out_name or adapter.name
    cases = [c for c in read_cases(split) if not ids or c["id"] in ids]
    out_dir = RESULTS / name
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{split}.jsonl"
    done = {r["id"]: r for r in read_jsonl(path) if not r.get("error", "") or not str(r["error"]).startswith("harness")}
    todo = [c for c in cases if c["id"] not in done]
    print(f"{name} on {split}: {len(cases)} cases, {len(done)} already done, {len(todo)} to run", flush=True)

    # Warm the repo caches once, serially, so workers don't race to clone.
    for r in {c["repo"] for c in todo}:
        repo_cache(next(x for x in load_repos() if x["name"] == r))

    results = dict(done)
    t0 = time.monotonic()
    with ProcessPoolExecutor(workers) as pool:
        futs = {pool.submit(_run_case, adapter_name, command, c, python, timeout): c["id"] for c in todo}
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            results[r["id"]] = r
            if i % 10 == 0 or i == len(todo):
                write_jsonl(path, [results[k] for k in sorted(results)])
                rate = (time.monotonic() - t0) / i
                print(f"  {i}/{len(todo)}  ~{rate * (len(todo) - i) / 60:.0f} min left", flush=True)
    write_jsonl(path, [results[k] for k in sorted(results)])

    meta = {
        "adapter": name, "adapter_version": adapter.version(), "split": split,
        "claimbench": __version__,
        "dataset_sha256": sha256_file(CASES / f"{split}.jsonl"),
        "python": sh([python, "-c", "import sys; print(sys.version.split()[0])"]).stdout.strip(),
        "machine": {"system": platform.system(), "cpus": os.cpu_count(), "workers": workers},
        "finished": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "timeout": timeout,
    }
    (out_dir / f"{split}.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return path

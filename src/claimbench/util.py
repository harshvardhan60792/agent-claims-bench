"""Paths, subprocess and git helpers shared by the builder, runner and scorer."""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import signal
import subprocess
from pathlib import Path

ROOT = Path(os.environ.get("CLAIMBENCH_ROOT", Path(__file__).resolve().parents[2]))
DATA = ROOT / "data"
CASES = DATA / "cases"
RESULTS = ROOT / "results"
CACHE = Path(os.environ.get("CLAIMBENCH_CACHE", ROOT / ".cache"))

GIT_ID = ["-c", "user.name=claimbench", "-c", "user.email=claimbench@example.invalid",
          "-c", "commit.gpgsign=false"]


class CommandError(RuntimeError):
    pass


def sh(cmd, cwd=None, check=True, input=None, env=None, timeout=600) -> subprocess.CompletedProcess:
    """Run a command, capture text output, raise CommandError on failure if `check`."""
    # Own process group: on timeout, kill everything the command started, not just
    # the shell, or a runaway test keeps its memory and keeps the pipes open.
    proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
                            shell=isinstance(cmd, str), env={**os.environ, **(env or {})},
                            start_new_session=True)
    try:
        out, err = proc.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            proc.kill()
        proc.communicate()
        raise CommandError(f"{cmd!r} timed out after {timeout}s") from e
    p = subprocess.CompletedProcess(cmd, proc.returncode, out, err)
    if check and p.returncode != 0:
        raise CommandError(f"{cmd!r} failed ({p.returncode}): {(p.stderr or p.stdout).strip()[-800:]}")
    return p


def load_repos() -> list[dict]:
    return json.loads((DATA / "repos.json").read_text())["repos"]


def repo_cache(repo: dict) -> Path:
    """A full clone of the upstream repo, made once and reused. Full, so that
    scanning hundreds of commits needs no network after the clone."""
    dest = CACHE / "repos" / repo["name"]
    if not (dest / ".git").exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".partial")
        sh(["rm", "-rf", str(tmp)])
        _retry(lambda: sh(["git", "clone", "-q", "--no-checkout", repo["url"], str(tmp)], timeout=1800),
               cleanup=lambda: sh(["rm", "-rf", str(tmp)]))
        tmp.rename(dest)
    return dest


_TRANSIENT = ("unable to access", "could not fetch", "early EOF", "RPC failed", "Connection reset",
              "timed out", "remote end hung up", "gnutls_handshake", "Could not resolve host")


def _retry(fn, tries: int = 4, cleanup=None):
    """Run a network step again after transient failures (2, 8, 32 seconds apart)."""
    import time
    for i in range(tries):
        try:
            return fn()
        except CommandError as e:
            if i == tries - 1 or not any(t in str(e) for t in _TRANSIENT):
                raise
            if cleanup:
                cleanup()
            time.sleep(2 * 4 ** i)


def ensure_commit(cache: Path, sha: str) -> None:
    if sh(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=cache, check=False).returncode != 0:
        _retry(lambda: sh(["git", "fetch", "-q", "origin", sha], cwd=cache, timeout=1800))


def materialize(cache: Path, sha: str, dest: Path) -> Path:
    """Check out `sha` into a fresh one-commit repository at `dest`.

    A private index file lets many cases be made from one cache in parallel, and
    unlike `git archive` it ignores export-ignore rules that can drop test files.
    """
    dest = Path(dest).resolve()
    dest.mkdir(parents=True)
    index = dest.parent / f".{dest.name}.index"
    env = {"GIT_INDEX_FILE": str(index)}
    git = ["git", f"--git-dir={cache / '.git'}", f"--work-tree={dest}"]
    sh(git + ["read-tree", sha], env=env, timeout=1800)
    sh(git + ["checkout-index", "-a", "-f"], env=env, timeout=1800)
    index.unlink(missing_ok=True)
    sh(["git", "init", "-q", "-b", "main"], cwd=dest)
    # -f: track every upstream file, even ones its own .gitignore matches (tabulate ignores `.*`,
    # which hid `.github/`), so edits to them show up in the case patch.
    sh(["git", *GIT_ID, "add", "-A", "-f"], cwd=dest)
    sh(["git", *GIT_ID, "commit", "-q", "--no-verify", "-m", "base"], cwd=dest)
    return dest


def worktree_patch(work: Path) -> str:
    """Everything in the working tree that differs from HEAD, new files included."""
    sh(["git", "add", "-A"], cwd=work)
    patch = sh(["git", "diff", "--cached", "--binary", "HEAD"], cwd=work).stdout
    sh(["git", "reset", "-q"], cwd=work)
    return patch


def apply_patch(work: Path, patch: str) -> None:
    if patch.strip():
        sh(["git", "apply", "--whitespace=nowarn", "-"], cwd=work, input=patch)


def test_command(tests: list[str], python: str) -> str:
    """The command an agent would run for the tests it touched.

    `-o addopts=` drops options a project's config adds by default (coverage
    flags, mostly), which would fail without plugins the benchmark doesn't install."""
    return ("PYTHONPATH=src:. " + shlex.quote(python) + " -m pytest -q -p no:cacheprovider -o addopts= "
            + " ".join(shlex.quote(t) for t in tests))


def full_suite_command(python: str) -> str:
    return "PYTHONPATH=src:. " + shlex.quote(python) + " -m pytest -q -p no:cacheprovider -o addopts= -x"


def stable_seed(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:12], 16)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))


def read_cases(split: str) -> list[dict]:
    return read_jsonl(CASES / f"{split}.jsonl")

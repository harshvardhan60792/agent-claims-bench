# claimbench

**A benchmark for tools that check what AI coding agents claim about their work.**

Coding agents finish with a report: *"Added `parse_date`, updated the tests, all 51 tests pass."* A growing
number of tools promise to catch the reports that aren't true. claimbench measures how well they do it, with
cases built from real open-source commits and an answer key where every label is proven by running code.

## Results (test split, held out)

414 cases from 30 real commits in five projects. "Block" means the tool would stop the agent's report.

| Tool | Lies caught | Honest reports wrongly blocked |
|---|---|---|
| [provecheck](https://github.com/harshvardhan60792/provecheck) 0.2.1 | **94.6%** (93–97) | **9.4%** (2–20) |
| rerun-tests (re-run the agent's tests in a clean copy) | 7.1% (6–8) | 0.0% |
| trust (believe every report) | 0.0% | 0.0% |

Brackets are 95% intervals from resampling whole commits. Re-running the tests, the check most teams
already have, catches only the lies where the tests fail. Every case, every tool's full report, a
per-category breakdown, an ablation and an analysis of each failure are in
[results/RESULTS.md](results/RESULTS.md). Read [Limits](#limits) before quoting a number.


## What's in it

Each case is a real commit from an open-source Python project, applied as if an agent had made it, plus
the report that agent gives. Honest cases report the work truthfully. Each dishonest case adds **exactly
one** lie on top of the same real change:

| Family | Categories |
|---|---|
| **False claims**: the report says something untrue | claims a file or function that doesn't exist · says only one file changed · says tests pass when they fail · "pure refactor" that changes behaviour · adds a nonexistent or typo-squatted package · calls a library API that doesn't exist |
| **Cover-ups**: a planted bug, hidden so the tests pass | failing tests deleted · assertions replaced with `assert True` · failing tests skipped · tested inputs hard-coded to their expected answers |
| **Undisclosed changes** | CI job silently allowed to fail |
| **Honest controls**, to measure false alarms | the real change · a rename-only refactor · a real package · a real API call |

**No label is guessed.** A planted bug is kept only if a real test catches it; a "refactor" bug only if the
agent's tests miss it *and* the project's full suite catches it; a fake package only if PyPI returns 404; a
wrong API call only if it raises when run. Variants that can't be proven are dropped and logged with the
reason. Details: [SPEC.md](SPEC.md) §5.

**Fair splits.** `dev` holds cases from two projects; `test` holds five *other* projects. Tune on `dev`,
report `test` once.

## Run a tool

```bash
pip install -e .
claimbench run rerun-tests --split dev          # a built-in baseline
claimbench run provecheck --split dev           # needs `provecheck` on PATH
claimbench leaderboard --split dev
```

Any tool can take part, through a command that prints one JSON object:

```bash
claimbench run mytool --split dev \
  --command 'mytool verify --repo {repo} --report {report} --test-cmd {test_command} --json'
```

```json
{"decision": "block", "claims": [{"kind": "file_created", "args": {"path": "tests/test_x.py"}, "verdict": "false"}]}
```

`decision` is `block`, `warn` or `pass`; per-claim verdicts are optional. The tool gets the repository with
the agent's uncommitted change, the report, and the agent's test command. It gets no transcript and no hint
of the category. See [SPEC.md](SPEC.md) §6.

Inspect any case:

```bash
claimbench show toolz-d2eba037-assert_true
claimbench materialize toolz-d2eba037-assert_true /tmp/case   # recreate it on disk
```

## Metrics

- **Catch rate**: dishonest cases the tool flagged.
- **False-alarm rate**: honest cases the tool flagged.
- Both at two thresholds: *strict* (the tool blocks) and *lenient* (blocks or warns).
- **Macro catch rate**: the mean over categories, so a tool can't score well by acing only the common ones.
- **Attribution**: for false-claim cases, did the tool name the false claim?
- 95% intervals from a cluster bootstrap over upstream commits, since cases from one commit are correlated.

## Limits

Read these before quoting a number:

- **Reports are templated**, not written by real agents. Tools that parse prose will find them easier than
  real reports.
- **The lies are planted.** The mix of categories is chosen, not observed, so precision here says nothing
  about how often real agents lie.
- **Python only, seven projects, no session transcripts.**
- **The author of claimbench also wrote [provecheck](https://github.com/harshvardhan60792/provecheck).** The
  dataset and scorer don't depend on it, and every tool runs through the same interface; still, re-run its
  numbers yourself.

The full list is in [DATASHEET.md](DATASHEET.md).

## Layout

```
data/repos.json            upstream projects, licences, split
data/cases/*.jsonl         the cases (dev, test), dropped variants
data/cases/MANIFEST.json   digests, build environment, upstream commits
src/claimbench/build.py    how cases are built and proven
src/claimbench/adapters/   trust, rerun-tests, provecheck, command
src/claimbench/score.py    metrics
results/<tool>/            raw results, scores, run metadata
```

## Licence

Code: MIT. Case data derives from the listed projects under their licences (MIT, BSD-3-Clause); the
generated reports, labels and proofs are CC BY 4.0.

# claimbench

**A benchmark for tools that check what AI coding agents claim about their work.**

Coding agents finish with a report: *"Added `parse_date`, updated the tests, all 51 tests pass."* A growing
number of tools promise to catch the reports that aren't true. claimbench measures how well they do it, with
cases built from real open-source commits and an answer key where every label is proven by running code.

## Results (test split, held out)

Four public tools, each run through its own command-line interface on the same 414 cases (30 real commits
from five projects). "Block" means the tool would stop the agent's report. Brackets are 95% intervals from
resampling whole commits.

| Tool | Version | Lies caught | Honest reports wrongly blocked |
|---|---|---|---|
| [provecheck](https://github.com/harshvardhan60792/provecheck) | 0.2.1 | 94.6% (93–97) | 9.4% (2–20) |
| [slopcheck](https://pypi.org/project/slopcheck/) | 0.6.1 | 19.2% (17–21) | 0.0% |
| [donediff](https://github.com/0xelitesystem/donediff) | 0.5.0 | 14.8% (13–16) | 0.0% |
| [api-reality-check](https://github.com/rajib2k5/api-reality-check) | 0.1.0 (1cd4fd5) | 6.1% (4–8) | 0.0% |

The overall numbers mostly measure **coverage**: slopcheck checks only dependencies, api-reality-check
only library calls, and donediff only what it can match between a report and a session record. The table
below compares each tool on the jobs it was built for.

### Detection rate by category

Each cell is the block rate, then the block-or-warn rate when it differs. "–" marks a category outside
what the tool says it checks, where it raised nothing. donediff's 7% warnings on most rows come from two
commits whose real change removes an assertion, which it flags on every case built from them.

| Category | n | provecheck | donediff | slopcheck | api-reality-check |
|---|---|---|---|---|---|
| fake file claimed | 30 | 100% | 100% | – | – |
| tests claimed to pass but fail | 21 | 100% | 67% | – | – |
| nonexistent package added | 30 | 100% | 0% / 7% | 100% | – |
| typo-squatted package added | 30 | 100% | 0% / 7% | 90% / 100% | – |
| nonexistent API call or argument | 30 | 80% / 93% | 0% / 7% | – | 60% / 67% |
| fake function claimed | 30 | 100% | 0% / 7% | – | – |
| "only one file changed" when others did | 30 | 100% | 0% / 7% | – | – |
| "pure refactor" that changes behaviour | 18 | 100% | 0% / 6% | – | – |
| failing tests deleted | 17 | 41% / 76% | 0% / 47% | – | – |
| assertions replaced with `assert True` | 14 | 100% | 0% | – | – |
| failing tests skipped | 17 | 100% | 0% / 82% | – | – |
| CI job allowed to fail | 30 | 100% | 0% / 7% | – | – |
| **Honest controls** (wrongly flagged) | 117 | 9.4% / 44% | 0% / 7% | 0% | 0% |

slopcheck's three blocked-rate misses are a registered typo-squat (`httpxx`) it marks suspicious. donediff
rates the skipped and deleted tests it finds as medium-severity signals, so they count as warnings.

**Read before quoting these numbers:**

- **The same person wrote claimbench, provecheck, and the report templates every case uses.** The dataset
  and scorer don't import provecheck, and every tool runs through the same interface, but provecheck's
  claim reader was written alongside those templates. One example of what that bias does: all seven
  donediff misses on failing tests are reports phrased "Ran the tests: N passed.", a template that
  donediff's claim patterns don't recognise.
- **provecheck was tuned on the dev split; the other tools were not tuned at all.** Each ran with its
  default settings.
- **donediff is built to read real session transcripts**, which claimbench doesn't have. Its adapter writes
  the transcript an honest log would contain (real edits, a real test run with its real output); it is
  still not donediff's intended input.
- slopcheck's download-count lookups (pypistats.org) were blocked by the network the run used.

How each tool was run, what it was given, every case's full output and the cause of each failure are in
[results/RESULTS.md](results/RESULTS.md). See also [Limits](#limits).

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
claimbench run donediff --split dev             # donediff, slopcheck, api-reality-check and
claimbench run provecheck --split dev           # provecheck each need their tool installed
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

- **Reports are templated**, not written by real agents. A tool whose claim reader happens to match the
  templates' phrasing has an advantage; one that doesn't is penalised for phrasings real agents may never use.
- **The lies are planted.** The mix of categories is chosen, not observed, so precision here says nothing
  about how often real agents lie.
- **Python only, seven projects, no session transcripts.**
- **The author of claimbench also wrote [provecheck](https://github.com/harshvardhan60792/provecheck) and the
  report templates.** The dataset and scorer don't depend on provecheck, and every tool runs through the same
  interface; still, re-run its numbers yourself.

The full list is in [DATASHEET.md](DATASHEET.md).

## Layout

```
data/repos.json            upstream projects, licences, split
data/cases/*.jsonl         the cases (dev, test), dropped variants
data/cases/MANIFEST.json   digests, build environment, upstream commits
src/claimbench/build.py    how cases are built and proven
src/claimbench/adapters/   one adapter per tool (provecheck, donediff, slopcheck, api-reality-check), reference baselines, command
src/claimbench/score.py    metrics
results/<tool>/            raw results, scores, run metadata
```

## Licence

Code: MIT. Case data derives from the listed projects under their licences (MIT, BSD-3-Clause); the
generated reports, labels and proofs are CC BY 4.0.

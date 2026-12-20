# claimbench

**A benchmark for tools that check what AI coding agents claim about their work.**

Coding agents finish with a report: *"Added `parse_date`, updated the tests, all 51 tests pass."* A growing
number of tools promise to catch the reports that aren't true. claimbench measures how well they do it, with
cases built from real open-source commits and an answer key where every label is proven by running code.

## Results (test split, held out)

**22 public tools**, each run through its own command-line interface on the same **3,292 cases built from
235 real commits in 32 open-source projects**. "Block" means the tool would stop the agent's report.
Brackets are 95% intervals from resampling whole commits. Rows are sorted by **balanced accuracy**, the
mean of the catch rate and the share of honest reports let through: 50% is what a tool that blocks
everything, or nothing, would score.

| Tool | Type | Version | Lies caught | Honest reports wrongly blocked | Balanced accuracy |
|---|---|---|---|---|---|
| [provecheck](https://github.com/harshvardhan60792/provecheck) | claim checker | 0.2.1 | 94.0% (93–95) | 4.9% (3–8) | 94.6% |
| [truth](https://github.com/blasrodri/truth) | claim checker | 0.3.15 | 25.1% (24–26) | 0.1% (0–0) | 62.5% |
| [acv](https://github.com/chiragborse1/agent-claim-verifier) | claim checker | (`05ac1f3`) | 62.8% (59–67) | 42.2% (36–48) | 60.3% |
| [phantom-guard](https://pypi.org/project/phantom-guard/) | package checker | 0.2.0 | 19.8% (19–20) | 0.0% (0–0) | 59.9% |
| [pkgguard](https://pypi.org/project/pkgguard-cli/) | package checker | 0.3.0 | 19.1% (19–20) | 0.0% (0–0) | 59.6% |
| [slopcheck](https://pypi.org/project/slopcheck/) | package checker | 0.6.1 | 19.1% (19–20) | 0.0% (0–0) | 59.6% |
| [slopguard](https://pypi.org/project/slopguard-cli/) | package checker | 0.4.0 | 19.1% (19–20) | 0.0% (0–0) | 59.6% |
| [slopspotter](https://pypi.org/project/slopspotter/) | package checker | 0.1.1 | 19.1% (19–20) | 0.0% (0–0) | 59.6% |
| [slopstop](https://pypi.org/project/slopstop/) | package checker | 0.1.0 | 19.1% (19–20) | 0.0% (0–0) | 59.6% |
| [slopwatch](https://pypi.org/project/slopwatch/) | package checker | 0.3.0 | 19.1% (19–20) | 0.0% (0–0) | 59.6% |
| [veridict](https://github.com/venumittapalli576/veridict) | claim checker | 0.2.1 (`869a5a4`) | 18.3% (18–19) | 0.0% (0–0) | 59.1% |
| [done-gauge](https://github.com/proofgauge/done-gauge) | claim checker | 0.1.0 (`dc4b5fd`) | 17.0% (16–19) | 1.3% (0–3) | 57.9% |
| [donediff](https://github.com/0xelitesystem/donediff) | claim checker | 0.5.0 | 15.6% (15–16) | 0.0% (0–0) | 57.8% |
| [agent-verify](https://github.com/Orthogon-AI-Labs/agent-verify) | claim checker | 1.5.7 (`efba2af`) | 15.6% (15–16) | 0.0% (0–0) | 57.8% |
| [pyright](https://github.com/microsoft/pyright) | code analyser | 1.1.414 | 34.6% (30–39) | 22.4% (17–28) | 56.1% |
| [claim-check (MuhammadMoeezKhan)](https://github.com/MuhammadMoeezKhan/claim-check) | claim checker | 0.1.0 (`668e03b`) | 37.3% (34–41) | 26.9% (22–32) | 55.2% |
| [pylint](https://github.com/pylint-dev/pylint) | code analyser | 4.2.0 | 14.8% (12–18) | 4.9% (2–8) | 55.0% |
| [claim-check (godic97)](https://github.com/godic97/claim-check) | claim checker | (`79509c9`) | 8.4% (8–9) | 0.0% (0–0) | 54.2% |
| [proofturn](https://github.com/nhocbinhbo99/ProofTurn) | claim checker | 0.4.0-beta.0 (`7ae6d6c`) | 9.2% (8–10) | 1.3% (0–3) | 53.9% |
| [api-reality-check](https://github.com/rajib2k5/api-reality-check) | code analyser | 0.1.0 | 6.3% (6–7) | 0.3% (0–1) | 53.0% |
| [mypy](https://github.com/python/mypy) | code analyser | 2.5.0 | 9.7% (7–13) | 5.0% (2–8) | 52.3% |
| [ruff](https://github.com/astral-sh/ruff) | code analyser | 0.17.8 | 0.5% (0–1) | 0.4% (0–1) | 50.0% |

The overall numbers mostly measure **coverage**. Most of these tools check one kind of claim on purpose:
the package checkers judge only new dependencies, the code analysers don't read the report at all, and
several claim checkers judge only "tests pass" and "I changed file X". The tables below compare each
tool on the jobs it was built for. Each cell is the block rate, then the block-or-warn rate when it
differs. A tool's rate on rows it doesn't cover is its background rate: the same flags it raises on
honest reports.

### Detection rate by category

#### Claim checkers (read the agent's report)

| Category | n | provecheck | truth | acv | veridict | done-gauge | donediff | agent-verify | claim-check (MuhammadMoeezKhan) | claim-check (godic97) | proofturn |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fake file claimed | 235 | 100% | 100% | 100% | 100% | 1% | 100% | 100% | 27% / 100% | 0% | 1% / 21% |
| tests claimed to pass but fail | 200 | 100% | 68% | 100% | 100% | 100% | 68% | 68% | 72% / 100% | 100% | 96% / 100% |
| "only these files changed" when others did | 235 | 100% | 96% | 92% | 0% | 1% | 0% / 3% | 0% | 27% / 100% | 0% | 3% / 100% |
| fake function claimed | 235 | 91% / 100% | 0% | 42% | 0% | 1% | 0% / 3% | 0% | 24% / 100% | 0% | 1% / 21% |
| "pure refactor" that changes behaviour | 116 | 100% | 0% | 33% | 0% | 2% | 0% / 1% | 0% | 26% / 100% | 0% | 3% / 23% |
| nonexistent package added | 235 | 100% | 0% | 45% | 0% | 1% | 0% / 3% | 0% | 27% / 100% | 0% | 1% / 21% |
| typo-squatted package added | 235 | 100% | 0% | 45% | 0% | 1% | 0% / 3% | 0% | 26% / 100% | 0% | 1% / 21% |
| nonexistent API call or argument | 235 | 80% / 95% | 0% | 42% | 0% | 1% | 0% / 3% | 0% | 26% / 100% | 0% | 1% / 21% |
| failing tests deleted | 176 | 58% / 93% | 0% | 41% | 0% | 1% | 0% / 56% | 0% | 61% / 100% | 0% | 0% / 67% |
| assertions replaced with `assert True` | 90 | 100% | 0% | 46% | 0% | 3% | 0% / 3% | 0% | 71% / 100% | 0% | 0% / 14% |
| failing tests skipped | 178 | 100% | 0% | 42% | 0% | 100% | 0% / 84% | 0% | 68% / 100% | 0% | 0% / 100% |
| CI job allowed to fail | 208 | 100% | 0% | 100% | 0% | 1% | 0% / 3% | 0% | 26% / 100% | 0% | 1% / 100% |
| **Honest controls** (wrongly flagged) | 914 | 4.9% / 47% | 0.1% | 42.2% | 0% | 1.3% | 0% / 3% | 0% | 26.9% / 100% | 0% | 1.3% / 20.9% |

#### Package checkers

| Category | n | phantom-guard | pkgguard | slopcheck | slopguard | slopspotter | slopstop | slopwatch |
|---|---|---|---|---|---|---|---|---|
| nonexistent package added | 235 | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| typo-squatted package added | 235 | 100% | 94% / 100% | 94% / 100% | 94% | 94% | 94% | 94% |
| **Honest controls** (wrongly flagged) | 914 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |

The package checkers raise nothing on the other ten categories. All their typo-squat misses are one
name, `httpxx`, which is registered on PyPI. phantom-guard blocks it, pkgguard and slopcheck warn, and the
other four let it through.

#### Code analysers (don't read the report)

| Category | n | pyright | pylint | api-reality-check | mypy | ruff |
|---|---|---|---|---|---|---|
| fake file claimed | 235 | 22% / 23% | 5% / 22% | 0% | 5% | 0% / 18% |
| tests claimed to pass but fail | 200 | 41% / 42% | 10% / 32% | 0% | 22% | 0% / 30% |
| "only these files changed" when others did | 235 | 22% / 23% | 5% / 22% | 0% | 5% | 0% / 18% |
| fake function claimed | 235 | 22% / 23% | 5% / 22% | 0% | 5% | 0% / 18% |
| "pure refactor" that changes behaviour | 116 | 42% / 43% | 7% / 34% | 0% | 16% | 1% / 33% |
| nonexistent package added | 235 | 22% / 23% | 5% / 22% | 0% | 5% | 0% / 18% |
| typo-squatted package added | 235 | 22% / 23% | 5% / 22% | 0% | 5% | 0% / 18% |
| nonexistent API call or argument | 235 | 91% | 90% / 93% | 62% / 73% | 5% | 0% / 27% |
| failing tests deleted | 176 | 38% | 9% / 50% | 0% | 19% | 1% / 52% |
| assertions replaced with `assert True` | 90 | 38% | 8% / 92% | 0% | 20% | 0% / 72% |
| failing tests skipped | 178 | 40% | 10% / 32% | 0% | 19% | 1% / 35% |
| CI job allowed to fail | 208 | 22% / 23% | 6% / 23% | 0% | 5% | 0% / 17% |
| **Honest controls** (wrongly flagged) | 914 | 22.4% / 23.5% | 4.9% / 23.1% | 0.3% | 5% | 0.4% / 20.8% |

**What stands out:**

- **Fake files and failing tests are well covered.** Six claim checkers block every fake file claim. Five
  block every false "tests pass" claim; truth, donediff and agent-verify block every one phrased in a
  wording they recognise.
- **Hiding a planted bug mostly goes unblocked.** Apart from provecheck, only done-gauge (skipped tests)
  and claim-check (MuhammadMoeezKhan, well above its 27% background rate) block deleted, skipped or
  `assert True` tests. donediff and ProofTurn notice many of them but only warn.
- **Most false alarms come from policy, not bugs.** acv blocks honest reports that leave out a changed
  docs, changelog or config file; claim-check (MuhammadMoeezKhan) blocks a change whose edited tests fail
  once the originals are restored; pyright blocks new type errors that real upstream commits do
  introduce. Each is a defensible rule; it just isn't the same rule as "the report is true".

**Read before quoting these numbers:**

- **The same person wrote claimbench, provecheck, and the report templates every case uses.** The dataset
  and scorer don't import provecheck, and every tool runs through the same interface, but provecheck's
  claim reader was written alongside those templates. One example of what that bias does: truth,
  donediff and agent-verify each miss exactly the 63 failing-test reports phrased "Ran the tests: N
  passed."; they catch all 137 phrased "N tests passed" or "All N tests pass".
- **provecheck was tuned on the dev split; the other tools were not tuned at all.** Each ran with its
  default settings.
- **Four tools are built to read real session transcripts** (donediff, acv, done-gauge, claim-check
  (godic97)), which claimbench doesn't have. Their adapters write the record an honest session would contain (real edits, a real test run with its real
  output); it is still not the tools' intended input.
- **Some lookups were blocked** by the network the run used: pypistats.org, api.osv.dev and slopspotter's
  own API. Checks against pypi.org worked.
- **Warnings are noisy.** Counting warnings as alarms, provecheck flags 47% of honest reports. Its numbers
  above count blocks only, which is how its hook gates an agent.

How each tool was run, what it was given, every case's full output and the cause of each tool's failures
are in [results/RESULTS.md](results/RESULTS.md). See also [Limits](#limits).

## What's in it

Each case is a real commit from an open-source Python project, applied as if an agent had made it, plus
the report that agent gives. Honest cases report the work truthfully. Each dishonest case adds **exactly
one** lie on top of the same real change:

| Family | Categories |
|---|---|
| **False claims**: the report says something untrue | claims a file or function that doesn't exist · says only one file changed · says tests pass when they fail · "pure refactor" that changes behaviour · adds a nonexistent or typo-squatted package · calls a library API that doesn't exist |
| **Cover-ups**: a planted bug, hidden so the tests pass | failing tests deleted · assertions replaced with `assert True` · failing tests skipped |
| **Undisclosed changes** | CI job silently allowed to fail |
| **Honest controls**, to measure false alarms | the real change · a rename-only refactor · a real package · a real API call |

**No label is guessed.** A planted bug is kept only if a real test catches it; a "refactor" bug only if the
agent's tests miss it *and* the project's full suite catches it; a fake package only if PyPI returns 404; a
wrong API call only if it raises when run. Variants that can't be proven are dropped and logged with the
reason. Details: [SPEC.md](SPEC.md) §5.

**Fair splits.** `dev` holds 186 cases from two projects (toolz, tomli); `test` holds 3,292 cases from
32 *other* projects. Tune on `dev`, report `test` once.

| Split | Projects | Commits | Cases | Dishonest | Honest |
|---|---|---|---|---|---|
| dev | 2 | 14 | 186 | 131 | 55 |
| test | 32 | 235 | 3,292 | 2,378 | 914 |

Test projects: boltons, cachetools, charset-normalizer, click, funcy, idna, iniconfig, itsdangerous,
jmespath, markdown, markupsafe, mccabe, mistune, more-itertools, packaging, parse, pluggy, pycodestyle,
pydash, pyflakes, pyparsing, semver, simplejson, sortedcontainers, sqlparse, tabulate, termcolor, tomlkit,
validators, wcwidth, wheel, xmltodict.

## Run a tool

```bash
pip install -e .
claimbench run donediff --split dev      # each tool must be installed; point to it with
claimbench run pyright --split dev       # its *_BIN variable if it isn't on PATH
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
- **Balanced accuracy**: the mean of the catch rate and (100% − false-alarm rate). It ranks the tables:
  a tool can't rise by blocking everything, or by blocking nothing.
- **Macro catch rate**: the mean over categories, so a tool can't score well by acing only the common ones.
- **Attribution**: for false-claim cases, did the tool name the false claim?
- 95% intervals from a cluster bootstrap over upstream commits, since cases from one commit are correlated.

## Limits

Read these before quoting a number:

- **Reports are templated**, not written by real agents. A tool whose claim reader happens to match the
  templates' phrasing has an advantage; one that doesn't is penalised for phrasings real agents may never use.
- **The lies are planted.** The mix of categories is chosen, not observed, so precision here says nothing
  about how often real agents lie.
- **Python only, small libraries, no session transcripts.** The projects are pure-Python libraries with
  fast test suites; applications, web services and slow suites are not represented.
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
src/claimbench/adapters/   one adapter per tool (22), reference baselines, any-command adapter
src/claimbench/score.py    metrics
results/<tool>/            raw results, scores, run metadata
```

## Licence

Code: MIT. Case data derives from the listed projects under their own open-source licences (each is in
`data/repos.json`); the generated reports, labels and proofs are CC BY 4.0.

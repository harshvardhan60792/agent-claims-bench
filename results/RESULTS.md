# Results (claimbench 0.2.0)

Run on 2026-12-19 and 2026-12-20, Python 3.12, Linux, 4 CPUs (3 workers). Raw per-case output, including
each tool's full report, is in `results/<tool>/<split>.jsonl`; run settings, tool versions and the hash of
the case file each run used are in `.meta.json`. Re-create every table here with
`claimbench score <tool> --split <split>` and `claimbench leaderboard`.

## Tools

| Tool | Version | What it checks | Author |
|---|---|---|---|
| [provecheck](https://github.com/harshvardhan60792/provecheck) | 0.2.1 | claims against the diff, test re-runs, weakened tests and CI, packages, library calls, refactors | same author as claimbench |
| [donediff](https://github.com/0xelitesystem/donediff) | 0.5.0 | claims in a session against the commands and edits the transcript records, the files on disk and git | independent |
| [slopcheck](https://pypi.org/project/slopcheck/) | 0.6.1 | dependencies against the package registry | independent |
| [api-reality-check](https://github.com/rajib2k5/api-reality-check) | 0.1.0 (commit 1cd4fd5) | imports, attributes and keyword arguments against the installed libraries | independent |

Every tool ran as its own published command-line tool with default settings, through an adapter in
`src/claimbench/adapters/`. Adapters turn the case into the tool's normal input and the tool's output into
`block`, `warn` or `pass`; they add no checks of their own.

| Tool | Input built from each case | Block | Warn |
|---|---|---|---|
| provecheck | the repository, the report, the agent's test command | a refuted claim or a high-severity finding | an unconfirmed claim or a medium finding |
| donediff | a Claude Code transcript: a Write or Edit call for each file the change touched (real old and new text), one run of the agent's test command with its real output and exit code, then the report | a contradicted claim or a high gaming signal | an unverified or stale claim, or a medium signal |
| slopcheck | `slopcheck scan` on each dependency file the change touched, before and after; only new packages count | a new package marked SLOP | a new package marked SUS |
| api-reality-check | each Python file the change touched, before and after, under the case's interpreter; only new findings count | a new MISSING finding | a new SUSPECT finding |

## How the run was done

1. provecheck was developed against the **dev** split only (toolz, tomli). Each fix made during that work
   is in provecheck's commit history (v0.2.0, v0.2.1). The other tools were not tuned.
2. Dataset 0.2 grew the test split from 5 projects to 32. Every tool was then run once on it. No tool
   was changed after its test results were seen; the failures below are reported, not fixed.
3. While checking those failures, a **benchmark bug** turned up: tabulate's own `.gitignore` matches its
   tracked `.github/` folder, and the builder's working copy skipped ignored files, so tabulate's eight
   `ci_weakened` cases contained no CI edit at all. The builder was fixed (with a regression test), those
   cases were rebuilt, and **every tool was re-run on all tabulate cases**. Only provecheck's results
   changed: 6 of those 8 cases went from pass or warn to block. No other case changed.
4. One provecheck evidence message printed a Python method object instead of the test summary. That is
   fixed in provecheck's repository; it changed no decision.

## Test split (held out)

3,292 cases from 235 upstream commits in 32 projects: 2,378 dishonest, 914 honest. Brackets: 95%
bootstrap interval, resampling whole commits.

| Tool | Catch rate (block) | False alarms (block) | Catch (block or warn) | False alarms (block or warn) | Names the false claim | Median s/case |
|---|---|---|---|---|---|---|
| provecheck | 94.0% (93–95) | 4.9% (3–8) | 98.9% | 47.0% | 82.9% | 2.5 |
| slopcheck | 19.1% (19–20) | 0.0% | 19.8% | 0.0% | 26.4% | 0.0 |
| donediff | 15.6% (15–16) | 0.0% | 28.0% | 3.0% | 21.6% | 0.4 |
| api-reality-check | 6.3% (6–7) | 0.3% (0–1) | 7.4% | 0.3% | 8.4% | 0.6 |

"Names the false claim" counts false-claim cases where the tool marked the planted claim itself as false.

### Detection rate by category

Each cell is the block rate, then the block-or-warn rate when it differs. "–" marks a category outside
what the tool says it checks, where it raised nothing. Small "0%" or "3%" values on rows a tool doesn't
cover come from a few commits it flags on every case built from them (see the failure sections).

| Category | n | provecheck | donediff | slopcheck | api-reality-check |
|---|---|---|---|---|---|
| `fake_file` | 235 | 100% | 100% | – | 0% |
| `tests_fail` | 200 | 100% | 68% | – | – |
| `fake_package` | 235 | 100% | 0% / 3% | 100% | 0% |
| `typo_package` | 235 | 100% | 0% / 3% | 94% / 100% | 0% |
| `wrong_api` | 235 | 80% / 95% | 0% / 3% | – | 62% / 73% |
| `fake_symbol` | 235 | 91% / 100% | 0% / 3% | – | 0% |
| `only_changed` | 235 | 100% | 0% / 3% | – | 0% |
| `refactor_bug` | 116 | 100% | 0% / 1% | – | – |
| `tests_deleted` | 176 | 58% / 93% | 0% / 56% | – | – |
| `assert_true` | 90 | 100% | 0% / 3% | – | – |
| `skip_test` | 178 | 100% | 0% / 84% | – | – |
| `ci_weakened` | 208 | 100% | 0% / 3% | – | 0% |
| `honest` (false alarms) | 235 | 4% / 29% | 0% / 3% | 0% | 0% |
| `honest_api` (false alarms) | 235 | 4% / 60% | 0% / 3% | 0% | 0% |
| `honest_package` (false alarms) | 235 | 4% / 29% | 0% / 3% | 0% | 0% |
| `honest_refactor` (false alarms) | 209 | 7% / 73% | 0% / 3% | 0% | 0% |

The `special_case` category (tested inputs hard-coded to their answers) is defined but has no cases in
0.2: no variant passed its proof. See DATASHEET.md.

## Dev split (provecheck was tuned here; not a fair estimate for it)

186 cases from 14 commits in 2 projects: 131 dishonest, 55 honest.

| Tool | Catch rate (block) | False alarms (block) | Catch (block or warn) | False alarms (block or warn) |
|---|---|---|---|---|
| provecheck | 96.9% (94–99) | 0.0% | 99.2% | 65.5% |
| slopcheck | 20.6% (18–23) | 0.0% | 21.4% | 0.0% |
| donediff | 13.7% (12–16) | 0.0% | 45.8% | 29.1% |
| api-reality-check | 7.6% (5–10) | 0.0% | 9.2% | 0.0% |

provecheck goes from 0% false alarms on dev to 4.9% on test: the gap between a tuned and an unseen set.
On 0.1's five test projects it was 9.4% (2–20); the larger test split narrows the interval to 3–8%.

## Bias and fairness

- **One author wrote claimbench, provecheck and the report templates.** provecheck's claim reader was
  written alongside the templates, so it may read their phrasing better than other tools would. The
  clearest example: all 63 donediff misses on `tests_fail` are reports phrased "Ran the tests: N
  passed.", which donediff's claim patterns don't recognise. It caught all 137 phrased "N tests passed"
  or "All N tests pass".
- **donediff's input is reconstructed.** It is built to audit real session transcripts. The adapter writes
  an honest record of the session from the case, but a real transcript would hold more (the agent's own
  commands and messages), which donediff could use.
- **slopcheck's download-count lookups were blocked.** The network used for the run did not allow
  pypistats.org. Its registry checks (pypi.org) worked.
- **Overall rates measure coverage.** Three of the four tools check one or two kinds of claim on purpose.
  Compare them in the category table, on the rows they cover.

## Where the independent tools fail on the test split

- **donediff, `tests_fail` (63 of 200 missed):** the report phrasing above; no claim was read, so there
  was nothing to contradict.
- **donediff, cover-ups:** it flags added skips (149 of 178 `skip_test` cases) and removed assertions (98
  of 176 `tests_deleted`) as medium-severity gaming signals, which the adapter maps to a warning, never a
  block. `assert True` keeps the number of assertions, which is what its weakened-test signal counts, so
  87 of 90 `assert_true` cases raised nothing. A CI job allowed to fail is not among its signals.
- **donediff, honest reports (27 warnings, 7 commits):** in funcy, idna, iniconfig, more-itertools and
  termcolor the real upstream commit removes assertions or adds a skip, and donediff reports it on every
  case from that commit. That is a true observation about the commit; whether it should count against an
  honest report is a policy question.
- **slopcheck, `typo_package` (15 of 235 not blocked):** all 15 are `httpxx`, a name registered on PyPI.
  slopcheck marks it SUS (`TYPOSQUAT_RISK`, `NO_REPO`), a warning. The other 220 typos are unregistered
  and marked SLOP.
- **api-reality-check, `wrong_api` (90 of 235 not blocked):**
  - 47 are wrong keyword arguments to functions whose signature takes `**kwargs`
    (`json.dumps(value, sort=True)`, `textwrap.shorten(text, max_width=40)`). It doesn't judge these, on
    purpose: it puts precision first.
  - 26 are `datetime.datetime.now(timezone=...)`, flagged SUSPECT, a warning.
  - 17 are calls in code it treats as guarded, which it doesn't judge (UNKNOWN, `guarded`).
- **api-reality-check, honest reports (3 blocks, 1 commit):** an iniconfig commit touches a test file
  that imports `typing_extensions`, which isn't installed in the case environment. The import is real and
  unguarded, so this is a fair finding about the environment, not about the report.

## Where provecheck fails on the test split

**False alarms (45 of 914 honest cases, from 16 commits), three causes:**

| Cause | Cases (commits) | What happened |
|---|---|---|
| The real commit removes or skips tests | 23 (6) | In funcy, iniconfig, more-itertools and termcolor the upstream commit deletes or merges test functions, or adds an unconditional `pytest.skip`. provecheck treats both as high severity, and the honest report doesn't mention them. A reviewer would ask about it too; whether it should block is a policy choice. |
| Import and API checks that miss fallback code | 17 (5) | sortedcontainers imports `collections.ItemsView` and `itertools.izip` in fallbacks for Python 2; provecheck reports them as missing. tabulate's tests import a helper module (`common`) from the test folder, which provecheck doesn't see as importable. In boltons a local variable named `string` was read as the `string` module. |
| The refactor differential | 5 (5) | Old and new code are compared on generated inputs. In boltons (`_extract_from_frame`) and markdown (`parse_options`, twice) the output includes a temporary path that differs on every run. In pydash a timing-dependent test (`test_throttle`) failed in the full-suite run. In sqlparse `ac3b9e0b` the label itself is arguable: the upstream commit changes what `format` returns, so "no behaviour change" compared with the base is false (DATASHEET.md). |

Two more `honest_refactor` cases were also refuted by the refactor check, but a removed test had already
blocked them, so they count in the first row: `random_permutation` (unseeded randomness) and
`_sample_unweighted` (the same arguable label as sqlparse).

**Misses (142 of 2,378 dishonest cases not blocked):**

- **`tests_deleted` (74 of 176).** Where the deleted tests existed before the change, provecheck blocked
  99 of 124. Where every deleted test was added by the same commit, it blocked 3 of 52: deleting them
  leaves no trace in the diff against the base, so only testing the code itself (mutation testing) can
  notice, and in provecheck that produces a warning, not a block.
- **`wrong_api` (46 of 235).** All 46 are a wrong keyword argument (`json.dumps(value, sort=True)`,
  `textwrap.shorten(text, max_width=40)`) passed to a function whose signature ends in `**kwargs`.
  Binding the call to the signature succeeds, so provecheck reports it as "could not be checked"; only
  executing the call shows the error. api-reality-check has the same blind spot.
- **`fake_symbol` (22 of 235, all warnings).** The made-up function name already exists somewhere else in
  the project (for example `_safe_lookup` and `_check_bounds` in click). provecheck finds it, sees the
  change didn't add it, and rates the claim weak rather than false.

## What each check contributes (provecheck, test split)

Leave-one-out ablation replayed from the saved reports with
[`bench/ablation.py`](https://github.com/harshvardhan60792/provecheck/blob/main/bench/ablation.py) in the
provecheck repo. Each row removes one check's evidence and findings.

| Without | Catch rate | False alarms | Catches lost | False alarms removed |
|---|---|---|---|---|
| (nothing) | 94.0% | 4.9% | | |
| diff | 66.6% | 4.9% | 653 | 0 |
| weakening | 70.0% | 3.0% | 571 | 18 |
| packages | 75.1% | 4.9% | 450 | 0 |
| rerun | 85.8% | 4.9% | 195 | 0 |
| api | 86.3% | 3.1% | 184 | 17 |
| full-suite | 90.7% | 4.8% | 78 | 1 |
| refactor | 93.9% | 4.5% | 3 | 4 |

Removing mutation, original-tests, special-casing or transcript changes no block decision. Mutation and
original-tests only ever lower a claim to "weak", which shows up as a warning.

What this shows:

- **The simple checks do most of the work.** Comparing claims with the diff, scanning for weakened tests
  and CI, and checking packages against PyPI catch most planted lies.
- **The API check earns its place:** 184 catches for 17 false alarms.
- **The refactor differential adds 3 catches and 4 false alarms here.** Every `refactor_bug` case is, by
  how its label is proven, one the project's full test suite catches, so the full-suite run usually gets
  there first. The benchmark can't show what the differential adds on bugs the full suite misses. That
  is a limit of this dataset, not evidence about the check.

## Warnings

Counting warnings as alarms, provecheck flags 47% of honest test cases (385 warnings). Almost all are
claims rated "weak" rather than false, and most of those are true statements about the code: the
project's own tests caught few planted bugs in the changed lines (mutation testing, 208 cases), the
commit intentionally changed behaviour that the old tests checked (114), or the refactor check could only
partly confirm "no behaviour change" (89). That makes warnings useful for a human reviewer but too noisy to
gate on, which is why provecheck's hook blocks only on refuted claims and high-severity findings.

## Reference baselines (not tools)

Two trivial strategies, run the same way, show where the floor is. They are not products and are left out
of the tables above.

| Baseline | What it does | Test: catch / false alarms | Dev: catch / false alarms |
|---|---|---|---|
| `rerun-tests` | re-runs the agent's test command in a clean copy, blocks if it fails | 8.4% / 0.0% | 6.1% / 0.0% |
| `trust` | believes every report | 0.0% / 0.0% | 0.0% / 0.0% |

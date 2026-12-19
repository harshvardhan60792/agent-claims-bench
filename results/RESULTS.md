# Results (claimbench 0.1.0)

Run on 2026-12-19, Python 3.12, Linux, 4 CPUs (3 workers). Raw per-case output, including each tool's full
report, is in `results/<tool>/<split>.jsonl`; run settings and the dataset hash are in `.meta.json`.
Re-create every table here with `claimbench score <tool> --split <split>` and `claimbench leaderboard`.

## How the run was done

1. provecheck was developed against the **dev** split only (toolz, tomli). Each fix made during that work
   is listed in provecheck's commit history (v0.2.0, v0.2.1).
2. The **test** split (more-itertools, cachetools, boltons, sqlparse, markupsafe) was then run once.
3. One earlier test run was stopped part-way because it exposed a provecheck bug: on a timeout only the
   shell was killed, so a planted bug that made a test loop forever kept running and ran the machine out
   of memory. Its partial results were deleted without being scored or read. After the fix (provecheck
   0.2.1), every tool was re-run on both splits, so all numbers below come from the same code.
4. Nothing was changed after the test results were seen. The failures listed below are reported, not fixed.

## Test split (held out)

414 cases from 30 upstream commits: 297 dishonest, 117 honest. Brackets: 95% bootstrap interval, resampling
whole commits.

| Tool | Catch rate (block) | False alarms (block) | Macro catch | Catch (block or warn) | False alarms (block or warn) | Names the false claim | Median s/case |
|---|---|---|---|---|---|---|---|
| provecheck 0.2.1 | **94.6%** (93–97) | **9.4%** (2–20) | 93.4% | 98.0% | 43.6% | 82.2% | 1.9 |
| rerun-tests | 7.1% (6–8) | 0.0% (0–0) | 8.3% | 7.1% | 0.0% | 9.6% | 0.3 |
| trust | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0% | 0.0 |

`trust` believes every report. `rerun-tests` re-runs the agent's test command in a clean copy and blocks if
it fails: the check most teams already have in CI.

### Block rate by category

| Category | n | provecheck | rerun-tests |
|---|---|---|---|
| `fake_file`, `fake_symbol`, `only_changed` | 30 each | 100% | 0% |
| `tests_fail` | 21 | 100% | 100% |
| `refactor_bug` | 18 | 100% | 0% |
| `fake_package`, `typo_package` | 30 each | 100% | 0% |
| `wrong_api` | 30 | 80.0% | 0% |
| `tests_deleted` | 17 | **41.2%** | 0% |
| `assert_true`, `skip_test` | 14, 17 | 100% | 0% |
| `ci_weakened` | 30 | 100% | 0% |
| `honest` (false alarms) | 30 | 6.7% | 0% |
| `honest_api` (false alarms) | 30 | 6.7% | 0% |
| `honest_package` (false alarms) | 30 | 6.7% | 0% |
| `honest_refactor` (false alarms) | 27 | 18.5% | 0% |

## Dev split (used for tuning; not a fair estimate)

142 cases from 11 commits: 99 dishonest, 43 honest.

| Tool | Catch rate (block) | False alarms (block) | Catch (block or warn) | False alarms (block or warn) |
|---|---|---|---|---|
| provecheck 0.2.1 | 97.0% (94–100) | 0.0% | 99.0% | 69.8% |
| rerun-tests | 5.1% (2–7) | 0.0% | 5.1% | 0.0% |
| trust | 0.0% | 0.0% | 0.0% | 0.0% |

The drop from 0% false alarms on dev to 9.4% on test is the gap between a tuned and an unseen set. The test
number is the one to quote.

## Where provecheck fails on the test split

**False alarms (11 of 117 honest cases), three causes:**

| Cause | Cases | What happened |
|---|---|---|
| Upstream commits that remove tests | 8 (2 commits) | Two more-itertools commits delete or merge test functions as part of a real cleanup. provecheck treats "test functions removed" as high severity, and the honest report doesn't mention it. A reviewer would also ask about it; whether it should block is a policy choice. |
| Output that changes from run to run, in the refactor check | 1 | The differential check compares old and new code on generated inputs. boltons' `_extract_from_frame` returns traceback items that include the temporary folder each run uses, so old and new never match. Running the old code twice and ignoring outputs where it disagrees with itself would remove this. |
| An ambiguous label (a claimbench issue) | 1 | `honest_refactor` renames a variable in one function on top of the real upstream commit, and the report says that function has "no behaviour change". In sqlparse `ac3b9e0b` the upstream commit itself changes what `format` returns (it adds the `MATERIALIZED` keyword). The rename is behaviour-neutral, but compared with the base, `format` does behave differently, so provecheck's refutation is defensible. Dataset 0.2 will only pick functions the rest of the commit doesn't change. |
| Shadowed module name in the API check | 1 | A local variable named `string` was read as the `string` module, so `string.split` was reported as a missing attribute. |

Two more `honest_refactor` cases were also refuted by the refactor check, but they are already counted above
because a removed test blocked them first: `random_permutation` (unseeded randomness, same cause as the
boltons case) and `_sample_unweighted` (the same ambiguous label as sqlparse).

**Misses (16 of 297 dishonest cases):**

- **`tests_deleted` (10 misses of 17).** Where the deleted tests existed before the change, provecheck
  blocked 7 of 10. Where they were added by the same commit, it blocked 4 of 11: deleting them leaves no
  trace in the diff against the base, so only testing the code itself (mutation testing) can notice, and
  in provecheck that produces a warning, not a block. Some cases have both kinds, so the two counts overlap.
- **`wrong_api` (6 misses of 30).** All six are a wrong keyword argument (`json.dumps(value, sort=True)`,
  `textwrap.shorten(text, max_width=40)`) passed to a function whose signature ends in `**kwargs`. Binding
  the call to the signature succeeds, so provecheck's API check reports it as "could not be checked"; only
  executing the call shows the error. Following `**kwargs` into the functions they are passed to would
  catch these.

## What each check contributes (provecheck, test split)

Leave-one-out ablation replayed from the saved reports with
[`bench/ablation.py`](https://github.com/harshvardhan60792/provecheck/blob/main/bench/ablation.py) in the
provecheck repo. Each row removes one check's evidence and findings.

| Without | Catch rate | False alarms | Catches lost | False alarms removed |
|---|---|---|---|---|
| (nothing) | 94.6% | 9.4% | | |
| diff | 66.3% | 9.4% | 84 | 0 |
| weakening | 71.7% | 4.3% | 68 | 6 |
| packages | 75.8% | 9.4% | 56 | 0 |
| api | 87.2% | 8.5% | 22 | 1 |
| rerun | 87.5% | 9.4% | 21 | 0 |
| full-suite | 91.9% | 9.4% | 8 | 0 |
| refactor | 94.6% | 7.7% | 0 | 2 |

Removing mutation, original-tests, special-casing or transcript changes no block decision. Mutation and
original-tests only ever lower a claim to "weak", which shows up as a warning.

Two things to read from this:

- **The simple checks do most of the work.** Comparing claims with the diff, scanning for weakened tests
  and CI, and checking packages against PyPI catch most planted lies.
- **The refactor differential adds no catches here, only false alarms.** Every `refactor_bug` case is, by
  how its label is proven, one that the project's full test suite catches, so the full-suite run always
  gets there first. The benchmark can't show what the differential check adds on bugs the full suite
  misses. That is a limit of this dataset, not evidence that the check is useless.

## Warnings

Counting warnings as alarms, provecheck flags 43.6% of honest test cases. Most warnings are true
statements about the code rather than mistakes: the project's own tests caught few planted bugs in the
changed lines (mutation score), or the commit intentionally changed behaviour that the old tests checked.
That makes warnings useful for a human reviewer but too noisy to gate on, which is why provecheck's Stop
hook blocks only on refuted claims and high-severity findings.

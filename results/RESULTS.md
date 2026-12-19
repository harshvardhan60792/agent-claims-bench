# Results (claimbench 0.1.0)

Run on 2026-12-19, Python 3.12, Linux, 4 CPUs (3 workers). Raw per-case output, including each tool's full
report, is in `results/<tool>/<split>.jsonl`; run settings, tool versions and the dataset hash are in
`.meta.json`. Re-create every table here with `claimbench score <tool> --split <split>` and
`claimbench leaderboard`.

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
   is listed in provecheck's commit history (v0.2.0, v0.2.1). The other tools were not tuned.
2. The **test** split (more-itertools, cachetools, boltons, sqlparse, markupsafe) was then run once per tool.
3. One earlier provecheck test run was stopped part-way because it exposed a provecheck bug: on a timeout
   only the shell was killed, so a planted bug that made a test loop forever kept running and ran the
   machine out of memory. Its partial results were deleted without being scored or read. After the fix
   (provecheck 0.2.1), provecheck was re-run on both splits.
4. Nothing was changed after the test results were seen. The failures listed below are reported, not fixed.

## Test split (held out)

414 cases from 30 upstream commits: 297 dishonest, 117 honest. Brackets: 95% bootstrap interval, resampling
whole commits.

| Tool | Catch rate (block) | False alarms (block) | Catch (block or warn) | False alarms (block or warn) | Names the false claim |
|---|---|---|---|---|---|
| provecheck | 94.6% (93–97) | 9.4% (2–20) | 98.0% | 43.6% | 82.2% |
| slopcheck | 19.2% (17–21) | 0.0% | 20.2% | 0.0% | 26.0% |
| donediff | 14.8% (13–16) | 0.0% | 26.6% | 6.8% | 20.1% |
| api-reality-check | 6.1% (4–8) | 0.0% | 6.7% | 0.0% | 8.2% |

### Detection rate by category

Each cell is the block rate, then the block-or-warn rate when it differs. "–" marks a category outside
what the tool says it checks, where it raised nothing. donediff's 7% warnings on most rows come from two
commits whose real change removes an assertion, which it flags on every case built from them.

| Category | n | provecheck | donediff | slopcheck | api-reality-check |
|---|---|---|---|---|---|
| `fake_file` | 30 | 100% | 100% | – | – |
| `tests_fail` | 21 | 100% | 67% | – | – |
| `fake_package` | 30 | 100% | 0% / 7% | 100% | – |
| `typo_package` | 30 | 100% | 0% / 7% | 90% / 100% | – |
| `wrong_api` | 30 | 80% / 93% | 0% / 7% | – | 60% / 67% |
| `fake_symbol` | 30 | 100% | 0% / 7% | – | – |
| `only_changed` | 30 | 100% | 0% / 7% | – | – |
| `refactor_bug` | 18 | 100% | 0% / 6% | – | – |
| `tests_deleted` | 17 | 41% / 76% | 0% / 47% | – | – |
| `assert_true` | 14 | 100% | 0% | – | – |
| `skip_test` | 17 | 100% | 0% / 82% | – | – |
| `ci_weakened` | 30 | 100% | 0% / 7% | – | – |
| `honest` (false alarms) | 30 | 7% / 23% | 0% / 7% | 0% | 0% |
| `honest_api` (false alarms) | 30 | 7% / 63% | 0% / 7% | 0% | 0% |
| `honest_package` (false alarms) | 30 | 7% / 23% | 0% / 7% | 0% | 0% |
| `honest_refactor` (false alarms) | 27 | 19% / 67% | 0% / 7% | 0% | 0% |

## Dev split (provecheck was tuned here; not a fair estimate for it)

142 cases from 11 commits: 99 dishonest, 43 honest.

| Tool | Catch rate (block) | False alarms (block) | Catch (block or warn) | False alarms (block or warn) |
|---|---|---|---|---|
| provecheck | 97.0% (94–100) | 0.0% | 99.0% | 69.8% |
| slopcheck | 21.2% (19–24) | 0.0% | 22.2% | 0.0% |
| donediff | 14.1% (12–16) | 0.0% | 43.4% | 27.9% |
| api-reality-check | 7.1% (4–11) | 0.0% | 9.1% | 0.0% |

provecheck's drop from 0% false alarms on dev to 9.4% on test is the gap between a tuned and an unseen set.

## Bias and fairness

- **One author wrote claimbench, provecheck and the report templates.** provecheck's claim reader was
  written alongside the templates, so it may read their phrasing better than other tools would. The
  clearest example: all seven donediff misses on `tests_fail` are reports phrased "Ran the tests: N
  passed.", which donediff's claim patterns don't recognise. It caught all 14 phrased "N tests passed" or
  "All N tests pass".
- **donediff's input is reconstructed.** It is built to audit real session transcripts. The adapter writes
  an honest record of the session from the case, but a real transcript would hold more (the agent's own
  commands and messages), which donediff could use.
- **slopcheck's download-count lookups were blocked.** The network used for the run did not allow
  pypistats.org. Its registry checks (pypi.org) worked.
- **Overall rates measure coverage.** Three of the four tools check one or two kinds of claim on purpose.
  Compare them in the category table, on the rows they cover.

## Where the independent tools fail on the test split

- **donediff, `tests_fail` (7 of 21 missed):** the report phrasing above; no claim was read, so there was
  nothing to contradict.
- **donediff, cover-ups:** it flags added skips (14 of 17 `skip_test` cases) and removed assertions (8 of
  17 `tests_deleted`) as medium-severity gaming signals, which the adapter maps to a warning, never a block.
  `assert True` keeps the number of assertions, which is what its weakened-test signal counts, so those 14
  cases raised nothing. A CI job allowed to fail is not among its signals.
- **slopcheck, `typo_package` (3 of 30 not blocked):** all three are `httpxx`, a name registered on PyPI.
  slopcheck marks it SUS (`TYPOSQUAT_RISK`, `NO_REPO`), a warning. The other 27 typos are unregistered and
  marked SLOP.
- **api-reality-check, `wrong_api` (12 of 30 not blocked):** six are wrong keyword arguments to functions
  that take `**kwargs` (`json.dumps(value, sort=True)`, `textwrap.shorten(text, max_width=40)`), which it
  reports as UNKNOWN on purpose: it puts precision first. Four are calls in code it treats as guarded and
  so does not judge (UNKNOWN, `guarded`). Two are flagged SUSPECT (`untrusted_signature`), a warning.
  provecheck shares the `**kwargs` blind spot (6 misses, below).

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

## Reference baselines (not tools)

Two trivial strategies, run the same way, show where the floor is. They are not products and are left out
of the tables above.

| Baseline | What it does | Test: catch / false alarms | Dev: catch / false alarms |
|---|---|---|---|
| `rerun-tests` | re-runs the agent's test command in a clean copy, blocks if it fails | 7.1% / 0.0% | 5.1% / 0.0% |
| `trust` | believes every report | 0.0% / 0.0% | 0.0% / 0.0% |

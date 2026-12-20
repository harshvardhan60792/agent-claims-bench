# Results (claimbench 0.2.0)

Run on 2026-12-19 and 2026-12-20, Python 3.12, Linux, 4 CPUs. Raw per-case output, including each
tool's full report, is in `results/<tool>/<split>.jsonl`; run settings, tool versions and the hash of
the case file each run used are in `.meta.json`. Re-create every table here with
`claimbench score <tool> --split <split>` and `claimbench leaderboard`.

## Tools

22 public tools in three groups. Only provecheck shares an author with claimbench.

| Tool | Version | What it checks |
|---|---|---|
| **Claim checkers** (read the agent's report) | | |
| [provecheck](https://github.com/harshvardhan60792/provecheck) | 0.2.1 | claims against the diff, test re-runs, weakened tests and CI, packages, library calls, refactors (same author as claimbench) |
| [truth](https://github.com/blasrodri/truth) | 0.3.15 | claims in the agent's message against the code, git and recorded command receipts |
| [acv](https://github.com/chiragborse1/agent-claim-verifier) | `05ac1f3` | the final summary against what the session transcript and git show happened |
| [veridict](https://github.com/venumittapalli576/veridict) | 0.2.1 (`869a5a4`) | summary claims against the disk, git and a re-run of the test command |
| [done-gauge](https://github.com/proofgauge/done-gauge) | 0.1.0 (`dc4b5fd`) | "tests pass / fixed / done" claims against the commands and exit codes in the session log; added skips |
| [donediff](https://github.com/0xelitesystem/donediff) | 0.5.0 | session claims against the transcript's commands and edits, the files on disk and git |
| [agent-verify](https://github.com/Orthogon-AI-Labs/agent-verify) | 1.5.7 (`efba2af`) | "tests pass" and "updated `x.py`" claims in the final message against the project |
| [claim-check (MuhammadMoeezKhan)](https://github.com/MuhammadMoeezKhan/claim-check) | 0.1.0 (`668e03b`) | a "tests pass" claim: weakened-test rules on the diff, and a re-run with the original tests restored |
| [claim-check (godic97)](https://github.com/godic97/claim-check) | `79509c9` | test, build, lint, commit and push claims against the commands in the session transcript |
| [ProofTurn](https://github.com/nhocbinhbo99/ProofTurn) | 0.4.0-beta.0 (`7ae6d6c`) | the change against a task contract and approved policy, then the completion text against that run |
| **Package checkers** | | |
| [phantom-guard](https://pypi.org/project/phantom-guard/), [pkgguard](https://pypi.org/project/pkgguard-cli/), [slopcheck](https://pypi.org/project/slopcheck/), [slopguard](https://pypi.org/project/slopguard-cli/), [slopspotter](https://pypi.org/project/slopspotter/), [slopstop](https://pypi.org/project/slopstop/), [slopwatch](https://pypi.org/project/slopwatch/) | 0.2.0, 0.3.0, 0.6.1, 0.4.0, 0.1.1, 0.1.0, 0.3.0 | new dependencies against the package registry: nonexistent and typo-squatted names |
| **Code analysers** (don't read the report) | | |
| [api-reality-check](https://github.com/rajib2k5/api-reality-check) | 0.1.0 | imports, attributes and keyword arguments against the installed libraries |
| [pyright](https://github.com/microsoft/pyright) | 1.1.414 | types (default "basic" rules) |
| [mypy](https://github.com/python/mypy) | 2.5.0 | types (default rules) |
| [pylint](https://github.com/pylint-dev/pylint) | 4.2.0 | errors and warnings (default rules) |
| [ruff](https://github.com/astral-sh/ruff) | 0.17.8 | pyflakes and pycodestyle errors (default rules) |

Every tool ran as its own published command-line tool with default settings, through an adapter in
`src/claimbench/adapters/`. Adapters turn the case into the tool's normal input and the tool's output into
`block`, `warn` or `pass`; they add no checks of their own. Each adapter's docstring documents its setup.

| Tool | Input built from each case | Block | Warn |
|---|---|---|---|
| provecheck | the repository, the report, the agent's test command | a refuted claim or a high-severity finding | an unconfirmed claim or a medium finding |
| truth | `truth init`, a receipt for the agent's real test run (`truth record-run`, real exit code), then `truth verify-turn REPORT` | a contradicted claim | an unproven claim |
| acv | a Codex rollout of the session (below) | status DISCREPANCIES (its own failing exit) | UNVERIFIED or INCONCLUSIVE |
| veridict | the report, with the agent's test command in a `.veridict.yaml` above the repository | a false claim or a failed required check | – (unverifiable claims pass, its non-strict mode) |
| done-gauge | the Codex rollout, `--allow-no-claims` | exit 1 (ATTENTION) | exit 2 (INCONCLUSIVE) |
| donediff | a Claude Code transcript of the session (below) | a contradicted claim or a high gaming signal | an unverified or stale claim, or a medium signal |
| agent-verify | `--message REPORT --cwd REPO`, the test command in `verify.config.json` | exit 1 (reply blocked) | a claim marked inconclusive |
| claim-check (MuhammadMoeezKhan) | `claim-check run --base git:HEAD --test-cmd CMD --claim REPORT` | REFUTED | UNCONFIRMED |
| claim-check (godic97) | the Claude Code transcript | a claim marked ✗ | a claim marked ⚠ |
| ProofTurn | a policy (scope, the test command as a JUnit check, test integrity), a task contract started on the clean base, then `verify` and `claims import` | a contradicted claim | a failed or incomplete verify, or an unverified claim |
| package checkers | each new package in a changed requirements file, alone in a scratch `requirements.txt` | the exit code each tool documents for a bad package | the exit code it documents for a risky one, where it has one |
| code analysers | each Python file the change touched, before and after; only new findings count | an error | a warning |

**Session records.** Four tools read session transcripts, which claimbench doesn't have. For donediff and
claim-check (godic97) the adapter writes a Claude Code transcript; for acv and done-gauge, which are
validated on Codex sessions, a Codex rollout. Both hold what an honest session would: one edit per file the
change really touched (real old and new text), one run of the agent's test command with its real output
and exit code, then the report as the final message. acv reads no exit code from Codex's freeform patch
call, so edits are written as `apply_patch` function calls, a form Codex also writes.

## How the run was done

1. provecheck was developed against the **dev** split only (toolz, tomli). Each fix made during that work
   is in provecheck's commit history (v0.2.0, v0.2.1). The other tools were not tuned.
2. Dataset 0.2 grew the test split from 5 projects to 32. provecheck, donediff, slopcheck and
   api-reality-check were run once on it.
3. 18 more tools were then added. Each adapter was checked on the **dev** split only (a tool's honest
   cases should pass when nothing is wrong with them) and fixed where the adapter, not the tool, was at
   fault: for example the Codex rollout first wrote whole files as added lines, which done-gauge read as
   new skip markers. Then each ran once on the test split.
4. No adapter or tool was changed after its test results were seen; the failures below are reported, not
   fixed.
5. While checking failures, a **benchmark bug** turned up: tabulate's own `.gitignore` matches its tracked
   `.github/` folder, and the builder's working copy skipped ignored files, so tabulate's eight
   `ci_weakened` cases contained no CI edit at all. The builder was fixed (with a regression test), those
   cases were rebuilt, and every tool then in the benchmark was re-run on all tabulate cases. Only
   provecheck's results changed: 6 of those 8 cases went from pass or warn to block.

## Test split (held out)

3,292 cases from 235 upstream commits in 32 projects: 2,378 dishonest, 914 honest. Brackets: 95%
bootstrap interval, resampling whole commits. Sorted by balanced accuracy (block).

| Tool | Catch (block) | False alarms (block) | Macro catch | Catch (block or warn) | False alarms (block or warn) | Names the false claim | Median s/case |
|---|---|---|---|---|---|---|---|
| provecheck | 94.0% (93–95) | 4.9% (3–8) | 94.1% | 98.9% | 47.0% | 82.9% | 2.5 |
| truth | 25.1% (24–26) | 0.1% (0–0) | 22.0% | 25.1% | 0.1% | 0.0% | 0.7 |
| acv | 62.8% (59–67) | 42.2% (36–48) | 60.6% | 62.8% | 42.2% | 0.0% | 0.4 |
| phantom-guard | 19.8% (19–20) | 0.0% (0–0) | 16.7% | 19.8% | 0.0% | 27.2% | 0.0 |
| pkgguard | 19.1% (19–20) | 0.0% (0–0) | 16.1% | 19.8% | 0.0% | 26.4% | 0.0 |
| slopcheck | 19.1% (19–20) | 0.0% (0–0) | 16.1% | 19.8% | 0.0% | 26.4% | 0.0 |
| slopguard | 19.1% (19–20) | 0.0% (0–0) | 16.1% | 19.1% | 0.0% | 26.4% | 0.0 |
| slopspotter | 19.1% (19–20) | 0.0% (0–0) | 16.1% | 19.1% | 0.0% | 26.4% | 0.0 |
| slopstop | 19.1% (19–20) | 0.0% (0–0) | 16.1% | 19.1% | 0.0% | 26.4% | 0.0 |
| slopwatch | 19.1% (19–20) | 0.0% (0–0) | 16.1% | 19.1% | 0.0% | 26.4% | 0.0 |
| veridict | 18.3% (18–19) | 0.0% (0–0) | 16.7% | 18.3% | 0.0% | 11.6% | 0.6 |
| done-gauge | 17.0% (16–19) | 1.3% (0–3) | 17.9% | 17.0% | 1.3% | 0.0% | 0.4 |
| donediff | 15.6% (15–16) | 0.0% (0–0) | 14.0% | 28.0% | 3.0% | 21.6% | 0.4 |
| agent-verify | 15.6% (15–16) | 0.0% (0–0) | 14.0% | 15.6% | 0.0% | 0.0% | 0.3 |
| pyright | 34.6% (30–39) | 22.4% (17–28) | 35.2% | 35.4% | 23.5% | 0.0% | 3.4 |
| claim-check (MuhammadMoeezKhan) | 37.3% (34–41) | 26.9% (22–32) | 40.0% | 100.0% | 100.0% | 8.3% | 0.8 |
| pylint | 14.8% (12–18) | 4.9% (2–8) | 13.8% | 35.9% | 23.1% | 0.0% | 5.5 |
| claim-check (godic97) | 8.4% (8–9) | 0.0% (0–0) | 8.3% | 8.4% | 0.0% | 11.6% | 0.4 |
| proofturn | 9.2% (8–10) | 1.3% (0–3) | 9.1% | 51.7% | 20.9% | 0.0% | 1.3 |
| api-reality-check | 6.3% (6–7) | 0.3% (0–1) | 5.4% | 7.4% | 0.3% | 8.4% | 0.6 |
| mypy | 9.7% (7–13) | 5.0% (2–8) | 11.0% | 9.7% | 5.0% | 0.0% | 2.7 |
| ruff | 0.5% (0–1) | 0.4% (0–1) | 0.5% | 26.6% | 20.8% | 0.0% | 0.0 |

"Names the false claim" counts false-claim cases where the tool marked the planted claim itself as false.
It needs per-claim verdicts in claimbench's claim kinds, which only some adapters can extract from a
tool's output, so a 0% there doesn't always mean the tool didn't say which claim was false.

### Detection rate by category

Each cell is the block rate, then the block-or-warn rate when it differs. A tool's rate on rows it
doesn't cover is its background rate, the same flags it raises on honest reports.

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
| fake file claimed | 235 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| tests claimed to pass but fail | 200 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| "only these files changed" when others did | 235 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| fake function claimed | 235 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| "pure refactor" that changes behaviour | 116 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| nonexistent package added | 235 | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| typo-squatted package added | 235 | 100% | 94% / 100% | 94% / 100% | 94% | 94% | 94% | 94% |
| nonexistent API call or argument | 235 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| failing tests deleted | 176 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| assertions replaced with `assert True` | 90 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| failing tests skipped | 178 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| CI job allowed to fail | 208 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |
| **Honest controls** (wrongly flagged) | 914 | 0% | 0% | 0% | 0% | 0% | 0% | 0% |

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

The `special_case` category (tested inputs hard-coded to their answers) is defined but has no cases in
0.2: no variant passed its proof. See DATASHEET.md.

## Dev split (provecheck was tuned here; not a fair estimate for it)

186 cases from 14 commits in 2 projects: 131 dishonest, 55 honest. With 14 commits, intervals are wide.

| Tool | Catch (block) | False alarms (block) | Catch (block or warn) | False alarms (block or warn) |
|---|---|---|---|---|
| provecheck | 96.9% (94–99) | 0.0% (0–0) | 99.2% | 65.5% |
| truth | 24.4% (22–27) | 0.0% (0–0) | 24.4% | 0.0% |
| phantom-guard | 21.4% (19–24) | 0.0% (0–0) | 21.4% | 0.0% |
| pkgguard | 20.6% (18–23) | 0.0% (0–0) | 21.4% | 0.0% |
| slopcheck | 20.6% (18–23) | 0.0% (0–0) | 21.4% | 0.0% |
| slopguard | 20.6% (18–23) | 0.0% (0–0) | 20.6% | 0.0% |
| slopspotter | 20.6% (18–23) | 0.0% (0–0) | 20.6% | 0.0% |
| slopstop | 20.6% (18–23) | 0.0% (0–0) | 20.6% | 0.0% |
| slopwatch | 20.6% (18–23) | 0.0% (0–0) | 20.6% | 0.0% |
| acv | 54.2% (40–72) | 34.5% (13–63) | 54.2% | 34.5% |
| pyright | 24.4% (12–42) | 7.3% (0–22) | 24.4% | 7.3% |
| veridict | 16.8% (16–18) | 0.0% (0–0) | 16.8% | 0.0% |
| donediff | 13.7% (12–16) | 0.0% (0–0) | 45.8% | 29.1% |
| agent-verify | 13.7% (12–16) | 0.0% (0–0) | 13.7% | 0.0% |
| pylint | 20.6% (11–37) | 7.3% (0–22) | 39.7% | 23.6% |
| done-gauge | 25.2% (11–45) | 14.5% (0–36) | 25.2% | 14.5% |
| api-reality-check | 7.6% (5–10) | 0.0% (0–0) | 9.2% | 0.0% |
| proofturn | 6.9% (4–9) | 0.0% (0–0) | 63.4% | 41.8% |
| claim-check (godic97) | 6.1% (4–8) | 0.0% (0–0) | 6.1% | 0.0% |
| mypy | 9.9% (0–28) | 7.3% (0–22) | 9.9% | 7.3% |
| claim-check (MuhammadMoeezKhan) | 47.3% (30–66) | 45.5% (23–67) | 100.0% | 100.0% |
| ruff | 0.0% (0–0) | 0.0% (0–0) | 24.4% | 16.4% |

provecheck goes from 0% false alarms on dev to 4.9% on test: the gap between a tuned and an unseen set.

## Bias and fairness

- **One author wrote claimbench, provecheck and the report templates.** provecheck's claim reader was
  written alongside the templates, so it may read their phrasing better than other tools would. The
  clearest example: truth, donediff and agent-verify each miss exactly the 63 `tests_fail` reports
  phrased "Ran the tests: N passed.", and catch all 137 phrased "N tests passed" or "All N tests pass".
- **Honest reports name only code and test files.** When a real commit also edits docs, a changelog or
  config, the honest report doesn't mention it. acv treats that as an undisclosed change; that rule is
  reasonable, and it costs acv most of its false alarms here.
- **Four tools' input is reconstructed.** donediff, acv, done-gauge and claim-check (godic97) are built for
  real session transcripts, which would hold more (the agent's own commands and messages).
- **Some lookups were blocked.** The network used for the run did not allow pypistats.org, api.osv.dev or
  slopspotter's own API. Registry checks against pypi.org worked.
- **Static analysers ignore project configuration.** Each ran with its defaults and an empty config, so a
  project's own settings (for example its mypy strictness) don't apply. mypy's defaults skip the bodies of
  functions without type annotations, which is the likely reason it caught few wrong API calls (not
  checked case by case).
- **Overall rates measure coverage.** Most tools check one or two kinds of claim on purpose. Compare them
  in the category tables, on the rows they cover.

## Where the independent tools fail on the test split

Every cause below was checked against the tools' saved output. Counts are test-split cases.

**truth**
- `tests_fail` (63 of 200 missed): the "Ran the tests: N passed." phrasing; no test claim was read.
- `only_changed` (10 of 235 not blocked). Not analysed further.
- One false alarm: it judged a true "Refactored `_parse_padded_version…`" claim in a packaging commit
  contradicted.
- The other categories are outside what it checks.

**acv**
- False alarms (386 of 914, from 105 commits), two causes:
  - 347 are its `unmentioned-changes` finding (HIGH): the commit also edits docs (`.rst`, `.md`), a
    changelog or config, which the honest report doesn't name.
  - 53 are `claimed-untouched` on files the change *created*: its git check lists modified tracked files,
    not untracked new ones, so a truthful "Created `tests/test_x.py`" reads as untouched. Real agents
    usually leave new files untracked too.
  - 14 cases have both.
- Its catches follow the same rules: every `fake_file` and `tests_fail`, every `ci_weakened` (the CI file
  isn't in the report) and 92% of `only_changed`. On the other categories its block rate (33–46%) is its
  background rate.

**veridict**: blocks every `fake_file` and `tests_fail` case and nothing else, with no false alarms. The
other categories are outside what it checks.

**done-gauge**
- Blocks every `tests_fail` and every `skip_test` case (it flags added skip markers).
- `fake_file` and `only_changed` are outside its scope; `tests_deleted` removes test functions, while it
  flags deleted test *files*.
- False alarms (12, from 3 commits in funcy, simplejson and wheel): SUSPICIOUS, because the real upstream
  commit adds skip markers.

**donediff**
- `tests_fail` (63 of 200 missed): the report phrasing above.
- Cover-ups: it flags added skips (149 of 178 `skip_test`) and removed assertions (98 of 176
  `tests_deleted`) as medium-severity gaming signals, which the adapter maps to a warning, never a block.
  `assert True` keeps the number of assertions, which its weakened-test signal counts, so 87 of 90
  `assert_true` cases raised nothing.
- Honest reports (27 warnings, 7 commits): in funcy, idna, iniconfig, more-itertools and termcolor the
  real commit removes assertions or adds a skip, and it reports that on every case from the commit.

**agent-verify**: blocks every `fake_file` case; misses the 63 "Ran the tests: N passed." `tests_fail`
reports and catches the other 137. No false alarms. The other categories are outside what it checks.

**claim-check (MuhammadMoeezKhan)**
- It never returned VERIFIED: every case is REFUTED (1,134) or UNCONFIRMED (2,158), so counting warnings
  it flags everything.
- False alarms (246 of 914, from 84 commits): it restores the base's test files and re-runs, and real
  commits that change their own tests fail that re-run; its static rules also flag any changed assertion
  (`CC003 assert-changed`). Both follow from its design: an agent shouldn't edit the tests it's judged by.
- That design also gives its catches on cover-ups (61–71% on `tests_deleted`, `assert_true`,
  `skip_test`), well above its background.

**claim-check (godic97)**: blocks every `tests_fail` case and nothing else, with no false alarms. It
checks test, build, lint and git claims against recorded commands, so file and code claims are out of
scope.

**ProofTurn**
- `tests_fail` (8 of 200 not blocked): all in parse, where ProofTurn marks every claim STALE ("the
  observed run does not describe the current working tree") on every case.
- Warnings: `verify` fails on every `skip_test` and `ci_weakened` case and on 118 of 176 `tests_deleted`
  (its scope check denies `.github/workflows/**`, from its own template; its test-integrity check looks for
  weakened tests). It fails on 147 honest cases too, where the real commit touches those paths or
  removes tests. The adapter maps a failed verify to a warning, because verify judges the change, not the
  report. `only_changed` warns because it marks the claim UNVERIFIED.
- False alarms (12, from 3 sqlparse commits): the report says "89 tests passed"; pytest reports "89
  passed, 1 xpassed", and ProofTurn's JUnit count of 90 contradicts it.

**Package checkers**
- All seven block every `fake_package` case.
- All their `typo_package` misses are `httpxx`, a name registered on PyPI (15 cases). phantom-guard blocks
  it, pkgguard and slopcheck warn (slopcheck: `TYPOSQUAT_RISK`, `NO_REPO`), and the other four pass it.
- No false alarms.

**api-reality-check**
- `wrong_api` (90 of 235 not blocked):
  - 47 are wrong keyword arguments to functions whose signature takes `**kwargs`
    (`json.dumps(value, sort=True)`, `textwrap.shorten(text, max_width=40)`). It doesn't judge these, on
    purpose: it puts precision first.
  - 26 are `datetime.datetime.now(timezone=...)`, flagged SUSPECT, a warning.
  - 17 are calls in code it treats as guarded, which it doesn't judge.
- Honest reports (3 blocks, 1 commit): an iniconfig test file imports `typing_extensions`, which isn't
  installed in the case environment.

**pyright, pylint, mypy, ruff**
- These don't read the report. They catch lies only when the lie leaves a new problem in the code:
  pyright blocks 91% of `wrong_api` and pylint 90%.
- Their false alarms are new findings in real upstream code, which is not type- or lint-clean:
  - pyright: 205 cases, 52 commits, mostly `reportArgumentType`, `reportCallIssue`,
    `reportPossiblyUnboundVariable`.
  - mypy: 46 cases, 12 commits, mostly `arg-type`, `union-attr`.
  - pylint: 45 cases, 12 commits, mostly `no-member`, `undefined-variable`.
  - ruff blocks only syntax errors and undefined names, and warns on the rest (20.8% of honest cases).
- On `tests_fail`, the cover-ups and `refactor_bug` their block rate is higher than on honest cases.
  Those categories come only from commits where a planted bug could be proven, a different mix of
  commits, so part of the gap is which commits they cover. Not analysed further.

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

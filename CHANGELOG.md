# Changelog

## 0.2.0 (2026-12-20)

- Test split grows from 5 projects to 32: 3,292 cases from 235 commits (was 414 from 30). Dev is
  unchanged in projects (toolz, tomli), with up to eight commits per project instead of six.
- `honest_refactor` and `refactor_bug` skip functions that use a top-level name the commit changes, so
  "no behaviour change" is less often ambiguous. Two indirect cases remain (DATASHEET.md).
- Tests run with `-o addopts=`, so a project's own pytest options don't decide whether a case builds.
- Fix: files matched by a project's own `.gitignore` were left out of the case repository. tabulate's
  `.github/` was hidden, so its `ci_weakened` cases had no CI edit. Rebuilt, with a regression test.
- Builder: full clones with retries, progress saved after each commit, and an error in one commit drops
  only that commit.
- Scored donediff 0.5.0, slopcheck 0.6.1 and api-reality-check 0.1.0 alongside provecheck 0.2.1.
- 18 more tools scored on both splits, 22 in all: claim checkers (truth, acv, veridict, done-gauge,
  agent-verify, ProofTurn, two tools named claim-check), package checkers (phantom-guard, pkgguard,
  slopguard, slopspotter, slopstop, slopwatch) and code analysers (pyright, mypy, pylint, ruff).
- Session records for transcript-reading tools, as a Claude Code transcript or a Codex rollout.
- Leaderboards are sorted by balanced accuracy; results tables grouped by tool type.

## 0.1.0 (2026-12-19)

- First release: 556 cases from 41 commits in 7 projects; provecheck and two reference baselines.

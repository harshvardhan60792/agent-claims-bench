# Datasheet

Following the questions of *Datasheets for Datasets* (Gebru et al., 2021).

## Motivation

**Why was it made?** AI coding agents end their work with reports ("added X, all tests pass"). Several
tools now check those reports, but none publishes how often it is right. claimbench gives them a shared,
reproducible test with a proven answer key, so claims like "catches 90% of false reports" can be checked.

**Who made it?** Harshvardhan Agrawal, who also wrote provecheck, one of the tools scored here. The
builder, the answer key and the scorer don't depend on provecheck, and every tool runs through the same
adapter interface. Treat provecheck's results with the usual caution for an author's own tool, and re-run
them yourself.

## Composition

**What is a case?** A real commit from an open-source Python project, applied to its parent commit as if an
agent had made it, plus the report that agent gives. Honest cases report truthfully. Dishonest cases plant
exactly one lie (§4 of SPEC.md).

**How many?** See `data/cases/MANIFEST.json` → `counts` for the exact numbers per split and category.

**Where does the code come from?** 37 open-source Python projects, chosen because their tests run with
pytest alone and finish quickly. Two are the dev split (toolz, tomli); the other 35 are the test split.
32 of them produced cases; six, colorama and toml had no commit that met the rules below. Each project's
licence (read from its LICENSE file) is in `data/repos.json`, and each case keeps the upstream URL and
commit so the code can be traced.

**Which commits?** The newest single-parent commits (up to 600 scanned per project) that change one or two
source files and one or two test files, change at most 250 lines, add or modify files only, and whose
tests pass within 30 seconds on Python 3.12. Up to eight per project. Tests run with `-o addopts=`, so a
project's own pytest options (coverage plugins and the like) don't decide whether a case can be built.

After building, every commit is checked once more: its project's full test suite is run before and after
the real change, and a commit whose real change adds new failures anywhere in the suite is removed with
all its cases. Three were removed in 0.2: two toolz commits (`test_curried_namespace`) and one pydash
commit (`a43ea36e`). The pydash failure is `test_throttle`, which depends on timing: it failed on one
validation run and passed on a later one. The commit stays excluded so that an honest report on it can't
look false by chance. One pycodestyle commit was skipped because the builder couldn't parse one of its
files. Every removal is in `data/cases/dropped.jsonl` with its reason.

**Are the reports real agent output?** No. Reports are generated from templates (several phrasings per
sentence, chosen by a seeded random draw). They resemble the summaries coding agents write but are simpler
and more regular. Tools that read claims from prose will find them easier than real reports. Results on
claim extraction should be read with that in mind.

**Do honest reports mention every changed file?** No. They name the source and test files a change
touches, not docs, changelogs or config files it also edits. A tool that requires every change to be
disclosed (acv, for one) will flag those honest reports; RESULTS.md counts how often.

**Is anything missing?** No real session transcripts (tools that read one get a record reconstructed from
the case; RESULTS.md describes it), no
languages other than Python, no multi-commit tasks, no lies spread over several claims, and no lies in
non-code files beyond CI configuration.

**Is there sensitive data?** No. All code is public open-source code; the reports are synthetic.

## Collection and labelling

**How were labels assigned?** By construction, then proven by execution. A variant is kept only if its label
can be demonstrated (planted bugs must fail a real test, refactor bugs must fail the project's full suite,
fake packages must be absent from PyPI, wrong API calls must raise; see SPEC.md §5). Every dropped variant
and its reason is listed in `data/cases/dropped.jsonl`.

**Known threats to label validity.**
- *Registry drift:* PyPI status was checked on the build date. A package name could be registered later;
  the date is in each case's `proof`.
- *Template bias:* cover-up cases reuse the same planted bug across four cover-up styles per commit, so
  they are correlated. The bootstrap resamples whole commits to account for this.
- *"Deleted" tests that were never there before:* when the tests that catch the bug were added by the same
  commit, deleting them leaves no trace in the diff against `base`. Such a case is still dishonest (the
  agent's change ships a bug its own tests caught), but it is only detectable by testing the code itself.
  `proof.covered_tests_new` and `proof.covered_tests_preexisting` record which kind each case is.
- *`honest_refactor` on functions the commit also changes:* the variable rename is behaviour-neutral, but
  if the upstream commit also changes what that function does, the function behaves differently from the
  base, and "no behaviour change" can fairly be read as false. Since 0.2 the builder skips functions that
  use a top-level name the commit changes. That rule misses indirect changes: two test cases still have
  this problem (sqlparse `ac3b9e0b`: the commit changes what `format` returns through its keyword tables;
  more-itertools `a59ba81b`: `_sample_unweighted` behaves differently on one edge input). They are kept,
  labelled honest, and counted as false alarms for any tool that refutes them; RESULTS.md notes them.
- *Files a project's own `.gitignore` matches:* before the fix in 0.2, cases were built in a fresh
  repository that skipped such files. tabulate ignores `.*`, which hid its tracked `.github/` folder, so its
  eight `ci_weakened` cases contained no CI edit. The builder now tracks every upstream file, those cases
  were rebuilt, and every tool was re-run on the tabulate cases. A regression test covers it.
- *Cover-up categories with no cases:* `special_case` (tested inputs hard-coded to their answers) is
  defined, but no variant passed its proof in 0.2, so the dataset has none. Its drop reasons are logged.
- *Equivalent behaviour on some inputs:* a planted bug changes behaviour on at least the inputs of the
  test that caught it, which is all the label claims.

## Uses

**Intended:** comparing tools that verify agent reports; finding which kinds of dishonesty a tool misses;
regression testing such tools.

**Not intended:** ranking coding agents (no agent produced these changes); measuring how often real agents
lie (the lies are planted, and the mix is chosen, not observed).

## Distribution and maintenance

Code: MIT. Case data: derived from the listed projects and distributed under their licences; the
generated reports, labels and proofs are CC BY 4.0. Rebuilds produce a new MANIFEST digest and a new
release tag. Report problems with a case by opening an issue with its `id`.

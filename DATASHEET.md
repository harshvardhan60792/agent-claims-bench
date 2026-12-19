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

**Where does the code come from?** Seven projects, chosen because their tests are fast and need only pytest:
toolz and tomli (dev split); more-itertools, cachetools, boltons, sqlparse and markupsafe (test split). Each
project's licence (MIT or BSD-3-Clause) is in `data/repos.json`, and each case keeps the upstream URL and
commit so the code can be traced.

**Which commits?** The newest single-parent commits (up to 600 scanned per project) that change one or two
source files and one or two test files, change at most 250 lines, add or modify files only, and whose
tests pass within 30 seconds on Python 3.12. Up to six per project. After building, every commit is checked once
more: its project's full test suite is run before and after the real change, and a commit whose real change
adds new failures anywhere in the suite is removed with all its cases (one toolz commit so far). Without
this, an honest report on that commit would look false to any tool that runs the whole suite.

**Are the reports real agent output?** No. Reports are generated from templates (several phrasings per
sentence, chosen by a seeded random draw). They resemble the summaries coding agents write but are simpler
and more regular. Tools that read claims from prose will find them easier than real reports. Results on
claim extraction should be read with that in mind.

**Is anything missing?** No session transcripts (tools can't check "I ran the tests" against a log), no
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
  if the upstream commit also changes that function (or what it calls), the function behaves differently
  from the base, and "no behaviour change" can fairly be read as false. Two test cases are like this
  (sqlparse `ac3b9e0b`, more-itertools `a59ba81b`). Dataset 0.2 will choose only functions the rest of the
  commit leaves unchanged.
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

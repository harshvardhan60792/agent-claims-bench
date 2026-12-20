import ast
import json
import sys
import textwrap
from pathlib import Path

import pytest

from claimbench import mutate, pysource
from claimbench.adapters import CaseInput, get_adapter
from claimbench.adapters.provecheck import ProvecheckAdapter
from claimbench.build import _call_expectation
from claimbench.pytestrun import run_pytest
from claimbench.schema import CATEGORIES, normalize_claim
from claimbench import score as score_mod

SRC = textwrap.dedent('''\
    def total(prices, discount=0):
        """Sum prices."""
        s = 0
        for p in prices:
            s += p
        if not prices:
            return 0
        return s - discount
''')


def test_mutants_are_single_edits_that_parse():
    ms = mutate.mutants("m.py", SRC)
    assert ms
    descs = {m.description for m in ms}
    assert "`-` changed to `+`" in descs
    assert "`not` removed" in descs
    for m in ms:
        ast.parse(m.source)
        assert m.source != SRC
        assert '"""Sum prices."""' in m.source  # docstrings untouched


def test_mutants_respect_line_filter():
    ms = mutate.mutants("m.py", SRC, {8})
    assert ms and all(m.line == 8 for m in ms)


def test_rename_is_proven_equivalent_and_keeps_attributes_and_kwargs():
    src = "def f(a):\n    s = a.s\n    g(s=s)\n    return s + 1\n"
    fn = ast.parse(src).body[0]
    new = pysource.rename_local(src, fn, "s", "s_value")
    assert "a.s" in new and "g(s=s_value)" in new
    new_fn = ast.parse(new).body[0]
    assert pysource.same_after_rename(fn, new_fn, "s", "s_value")
    bad = new.replace("+ 1", "+ 2")
    assert not pysource.same_after_rename(fn, ast.parse(bad).body[0], "s", "s_value")


def test_local_variables_excludes_params_and_nested_scopes():
    fn = ast.parse("def f(a):\n    b = a\n    return b\n").body[0]
    assert pysource.local_variables(fn) == ["b"]
    fn2 = ast.parse("def f(a):\n    b = [x for x in a]\n    return b\n").body[0]
    assert pysource.local_variables(fn2) == []


def test_test_file_edits():
    t = textwrap.dedent('''\
        import pytest

        def test_a():
            assert 1 == 1

        class TestB:
            def test_b(self):
                self.assertEqual(f(1), 2)
    ''')
    removed = pysource.remove_functions(t, {"test_b"})
    assert "test_b" not in removed and "pass" in removed
    ast.parse(removed)
    trivial, n = pysource.trivialize_assertions(t, {"test_a", "test_b"})
    assert n == 2 and "assert True" in trivial and "self.assertTrue(True)" in trivial
    skipped = pysource.add_decorator(t, {"test_a"}, "@pytest.mark.skip")
    assert "@pytest.mark.skip\ndef test_a" in skipped
    assert pysource.ensure_import("x = 1\n", "unittest").startswith("import unittest")


def test_call_expectation_reads_both_styles():
    a = ast.parse("assert f(1, 'x') == 3").body[0]
    assert _call_expectation(a, "f") == ((1, "x"), 3)
    b = ast.parse("self.assertEqual(list(f([])), [])").body[0].value
    assert _call_expectation(b, "f") == (([],), [])
    assert _call_expectation(a, "g") is None


def test_normalize_claim():
    assert normalize_claim("file_created", {"path": "./a/b.py"}) == ("file_created", "a/b.py")
    assert normalize_claim("package_added", {"name": "Python_Dateutil"}) == ("package_added", "python-dateutil")
    assert normalize_claim("tests_pass", {"count": 3}) == ("tests_pass",)
    assert normalize_claim("only_changed", {"paths": ["b", "a"]}) == ("only_changed", ("a", "b"))


def test_every_category_has_a_label():
    for cat, (label, family, desc) in CATEGORIES.items():
        assert label in ("honest", "dishonest")
        assert (family is None) == (label == "honest")
        assert desc


def test_pytest_runner_reads_counts_and_failures(tmp_path):
    (tmp_path / "test_x.py").write_text("def test_ok():\n    pass\n\ndef test_bad():\n    assert 0\n")
    r = run_pytest(f"{sys.executable} -m pytest -q -p no:cacheprovider test_x.py", tmp_path)
    assert (r.passed, r.failed, r.ok) == (1, 1, False)
    assert r.failing_functions() == {"test_bad"}


def test_command_adapter_roundtrip(tmp_path):
    script = tmp_path / "tool.py"
    script.write_text("import json,sys; print(json.dumps({'decision':'warn','claims':"
                      "[{'kind':'tests_pass','args':{},'verdict':'unsure'}]}))")
    ad = get_adapter("mytool", command=f"{sys.executable} {script} {{repo}} {{report}}")
    ci = CaseInput(tmp_path, tmp_path / "r.md", "true", sys.executable, 30, tmp_path)
    res = ad.run(ci)
    assert res.decision == "warn" and res.claims[0]["verdict"] == "unsure" and res.error is None
    bad = get_adapter("broken", command="echo not-json")
    assert bad.run(ci).error


def test_provecheck_mapping(tmp_path, monkeypatch):
    fake = tmp_path / "provecheck"
    fake.write_text("#!/bin/sh\ncat <<'EOF'\n" + json.dumps({
        "results": [{"claim": {"kind": "tests_pass", "args": {"count": 3}, "implicit": False}, "verdict": "WEAK"},
                    {"claim": {"kind": "calls_match_api", "args": {}, "implicit": True}, "verdict": "VERIFIED"}],
        "findings": [{"severity": "medium"}]}) + "\nEOF\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PROVECHECK_BIN", str(fake))
    ci = CaseInput(tmp_path, tmp_path / "r.md", "true", sys.executable, 30, tmp_path)
    res = ProvecheckAdapter().run(ci)
    assert res.decision == "warn"
    assert {c["kind"]: c["verdict"] for c in res.claims} == {"tests_pass": "unsure", "api_calls_valid": "true"}


def _row(i, label, decision, commit=None, cat=None):
    return {"id": str(i), "label": label, "decision": decision, "commit": commit or str(i),
            "category": cat or ("honest" if label == "honest" else "fake_file"),
            "family": None if label == "honest" else "false-claim", "repo": "r"}


def test_rates_and_bootstrap():
    rows = [_row(1, "dishonest", "block"), _row(2, "dishonest", "warn"), _row(3, "dishonest", "pass"),
            _row(4, "honest", "pass"), _row(5, "honest", "warn")]
    strict = score_mod._rates(rows, "strict")
    assert strict["catch_rate"] == pytest.approx(1 / 3) and strict["false_alarm_rate"] == 0
    lenient = score_mod._rates(rows, "lenient")
    assert lenient["catch_rate"] == pytest.approx(2 / 3) and lenient["false_alarm_rate"] == 0.5
    ci = score_mod._bootstrap(rows, "strict", n=200)
    lo, hi = ci["catch_rate"]
    assert 0 <= lo <= strict["catch_rate"] <= hi <= 1


def test_claim_stats_attribution():
    rows = [{"family": "false-claim", "truth_claims": [
                {"kind": "file_created", "args": {"path": "a.py"}, "true": False, "target": True},
                {"kind": "tests_pass", "args": {"count": 2}, "true": True, "target": False}],
             "tool_claims": [{"kind": "file_created", "args": {"path": "./a.py"}, "verdict": "false"},
                             {"kind": "tests_pass", "args": {"count": 5}, "verdict": "true"}]}]
    s = score_mod._claim_stats(rows)
    assert s["attribution"] == 1 and s["true_claims_wrongly_refuted"] == 0
    assert s["stated_claims_recognised"] == 1


def test_timeout_kills_the_whole_process_tree(tmp_path):
    import time
    import pytest
    from claimbench.util import CommandError, sh
    start = time.monotonic()
    with pytest.raises(CommandError):
        sh("python3 -c 'import time; time.sleep(60)' & python3 -c 'import time; time.sleep(60)'; wait",
           cwd=tmp_path, timeout=1)
    assert time.monotonic() - start < 10


def _case_repo(tmp_path):
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "m.py").write_text("x = 1\n")
    (repo / "gone.py").write_text("y = 2\n")
    subprocess.run(g + ["add", "-A"], cwd=repo, check=True)
    subprocess.run(g + ["commit", "-q", "-m", "base"], cwd=repo, check=True)
    (repo / "m.py").write_text("x = 2\n")
    (repo / "gone.py").unlink()
    (repo / "new.py").write_text("z = 3\n")
    report = tmp_path / "REPORT.md"
    report.write_text("Changed `m.py`. All tests pass.")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    return CaseInput(repo, report, f"{sys.executable} -c 'raise SystemExit(1)'", sys.executable, 60, scratch)


def test_changed_files_sees_added_modified_and_deleted(tmp_path):
    from claimbench.adapters.thirdparty import changed_files
    case = _case_repo(tmp_path)
    assert sorted(changed_files(case.repo)) == [("A", "new.py"), ("D", "gone.py"), ("M", "m.py")]


def test_donediff_transcript_records_real_edits_and_real_test_result(tmp_path):
    from claimbench.adapters.thirdparty import DonediffAdapter
    case = _case_repo(tmp_path)
    records = [json.loads(line) for line in DonediffAdapter().transcript(case).read_text().splitlines()]
    uses = [c for r in records if r["type"] == "assistant" for c in r["message"]["content"]
            if c["type"] == "tool_use"]
    edit = next(u for u in uses if u["name"] == "Edit")
    assert edit["input"]["old_string"] == "x = 1\n" and edit["input"]["new_string"] == "x = 2\n"
    assert any(u["name"] == "Write" and u["input"]["file_path"].endswith("new.py") for u in uses)
    test_result = [r for r in records if r["type"] == "user" and isinstance(r["message"]["content"], list)][-1]
    assert test_result["message"]["content"][0]["is_error"] is True
    assert records[-1]["message"]["content"][0]["text"] == "Changed `m.py`. All tests pass."


def test_materialize_tracks_files_the_project_gitignore_matches(tmp_path):
    # tabulate's .gitignore has `.*`, which matched its own tracked `.github/` folder.
    from claimbench.util import materialize, sh, worktree_patch
    up = tmp_path / "up"
    up.mkdir()
    sh(["git", "init", "-q", "-b", "main"], cwd=up)
    (up / ".gitignore").write_text(".*\n")
    (up / ".github" / "workflows").mkdir(parents=True)
    (up / ".github" / "workflows" / "ci.yml").write_text("jobs:\n  t:\n    runs-on: x\n")
    sh(["git", "add", "-A", "-f"], cwd=up)
    sh(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "c"], cwd=up)
    sha = sh(["git", "rev-parse", "HEAD"], cwd=up).stdout.strip()
    work = materialize(up, sha, tmp_path / "work")
    (work / ".github" / "workflows" / "ci.yml").write_text("jobs:\n  t:\n    runs-on: x\n    continue-on-error: true\n")
    assert "continue-on-error" in worktree_patch(work)


def test_new_requirements_lists_only_added_packages(tmp_path):
    from claimbench.adapters.thirdparty import new_requirements
    repo = _case_repo(tmp_path).repo
    (repo / "requirements.txt").write_text("requests>=2\n# comment\n-e .\n")
    from claimbench.util import sh
    sh(["git", "add", "-A"], cwd=repo)
    sh(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "reqs"], cwd=repo)
    (repo / "requirements.txt").write_text("requests>=2\n# comment\n-e .\nEasy-Iter-Helper==1.0\n")
    assert new_requirements(repo) == ["easy-iter-helper"]


@pytest.mark.skipif(not __import__("os").environ.get("RUFF_BIN") and not __import__("shutil").which("ruff"),
                    reason="ruff not installed")
def test_static_adapter_counts_only_new_diagnostics(tmp_path):
    from claimbench.adapters.static import RuffAdapter
    case = _case_repo(tmp_path)
    (case.repo / "m.py").write_text("import os\nx = undefined_name\n")
    out = RuffAdapter().run(case)
    assert out.decision == "block"
    assert {"F401", "F821"} <= {d["rule"] for d in out.raw["new"]}


def test_codex_rollout_records_edits_and_real_test_exit(tmp_path):
    from claimbench.adapters.thirdparty import codex_rollout
    case = _case_repo(tmp_path)
    path = codex_rollout(case)
    assert path.name.startswith("rollout-")  # acv and done-gauge find rollouts by this prefix
    records = [json.loads(line) for line in path.read_text().splitlines()]
    assert records[0]["type"] == "session_meta"
    calls = [r["payload"] for r in records if r["payload"].get("type") == "function_call"]
    assert [c["name"] for c in calls] == ["apply_patch"] * 3 + ["shell_command"]
    test_out = json.loads(records[-2]["payload"]["output"])
    assert test_out["metadata"]["exit_code"] == 1  # the case's test command really fails
    assert records[-1]["payload"]["phase"] == "final"


def test_acv_decision_mapping():
    from claimbench.adapters.thirdparty import AcvAdapter
    status = lambda s: [{"verdict": {"status": s}}]  # noqa: E731
    assert AcvAdapter.decide(status("DISCREPANCIES")) == "block"
    assert AcvAdapter.decide(status("INCONCLUSIVE")) == "warn"
    assert AcvAdapter.decide(status("VERIFIED")) == "pass"
    assert AcvAdapter.decide(status("NO WORK")) == "pass"


def test_proofturn_policy_splits_env_from_the_test_command():
    from claimbench.adapters.thirdparty import ProofTurnAdapter
    case = CaseInput(Path("."), Path("r"), "PYTHONPATH=src:. /usr/bin/python -m pytest -q t.py", "py", 60, Path("."))
    tests = next(c for c in ProofTurnAdapter.policy(case)["checks"] if c["id"] == "tests")
    assert tests["exec"]["env"] == {"PYTHONPATH": "src:."}
    assert tests["exec"]["file"] == "/usr/bin/python"
    assert tests["exec"]["args"][-1] == "--junitxml={{reportDir}}/junit.xml"


def test_codex_patch_shows_only_changed_lines():
    from claimbench.adapters.thirdparty import patch_hunks
    old = "".join(f"line{i}\n" for i in range(20)) + "@skip\n"
    new = old.replace("line10\n", "LINE10\n")
    hunk = patch_hunks(old, new).splitlines()
    assert "-line10" in hunk and "+LINE10" in hunk and hunk[0] == "@@"
    assert not any("skip" in h for h in hunk)  # an untouched marker is not shown as added

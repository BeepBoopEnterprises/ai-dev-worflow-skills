import json
import subprocess

import search
from factories import make_gh_hit
from search import GH_REPO_FIELDS, build_gh_command, default_runner, preflight_auth, run_searches


def _q(qid="q1", family="narrow", query="x", search_type="repos", component=None):
    return {"id": qid, "family": family, "component": component, "query": query, "search_type": search_type}


def test_repo_query_builds_gh_search_repos_with_json():
    cmd = build_gh_command(_q(query="sap quickbooks integration"), limit=100)
    assert cmd[:3] == ["gh", "search", "repos"]
    assert "sap quickbooks integration" in cmd
    assert cmd[cmd.index("--json") + 1] == GH_REPO_FIELDS
    assert cmd[cmd.index("--limit") + 1] == "100"


def test_query_follows_double_dash_so_a_leading_dash_is_not_a_flag():
    for stype, sub in (("repos", "repos"), ("code", "code")):
        cmd = build_gh_command(_q(query="--owner=evil", search_type=stype), limit=10)
        assert cmd[:3] == ["gh", "search", sub]
        i = cmd.index("--owner=evil")
        assert cmd[i - 1] == "--"
        # `--` ends option parsing, so EVERY flag must come before it and the
        # query must be last — a flag after `--` would be swallowed as a search
        # term (e.g. a lost `--json` makes gh emit table text, not JSON).
        assert i == len(cmd) - 1, "the query must be the last argument"
        assert cmd.index("--json") < cmd.index("--")
        assert cmd.index("--limit") < cmd.index("--")


def test_result_count_is_capped_at_100_even_when_more_fetched():
    hits = [make_gh_hit(fullName=f"o/r{i}") for i in range(150)]
    out = run_searches([_q()], lambda c: (0, json.dumps(hits), ""), limit=500, sleep=lambda s: None)
    assert len(out[0]["hits"]) == 100
    assert out[0]["truncated"] is True


def test_code_query_builds_gh_search_code():
    cmd = build_gh_command(_q(search_type="code", family="broad", query="import quickbooks"), limit=50)
    assert cmd[:3] == ["gh", "search", "code"]
    assert "import quickbooks" in cmd
    assert cmd[cmd.index("--limit") + 1] == "50"


def test_rate_limit_error_is_captured_not_raised():
    def runner(cmd):
        return (1, "", "API rate limit exceeded")

    out = run_searches([_q()], runner, sleep=lambda s: None)
    assert out[0]["error"] == "API rate limit exceeded"
    assert out[0]["hits"] == []
    assert out[0]["truncated"] is False


def test_successful_search_returns_parsed_hits():
    def runner(cmd):
        return (0, json.dumps([make_gh_hit(fullName="a/b")]), "")

    out = run_searches([_q(family="broad")], runner, sleep=lambda s: None)
    assert out[0]["hits"][0]["fullName"] == "a/b"
    assert out[0]["error"] is None
    assert out[0]["query_id"] == "q1"
    assert out[0]["family"] == "broad"
    assert out[0]["search_type"] == "repos"


def test_one_failing_query_does_not_abort_the_rest():
    calls = iter([(1, "", "boom"), (0, json.dumps([make_gh_hit()]), "")])

    def runner(cmd):
        return next(calls)

    queries = [
        _q(qid="q1", family="narrow", query="first query"),
        _q(qid="q2", family="component", query="second query", component="auth"),
    ]
    out = run_searches(queries, runner, sleep=lambda s: None)
    assert [r["query_id"] for r in out] == ["q1", "q2"]
    assert out[0]["error"] == "boom" and out[0]["hits"] == []
    assert out[1]["error"] is None and len(out[1]["hits"]) == 1


def test_truncated_true_when_more_than_limit_available():
    # search fetches limit+1 to probe for "more"; getting limit+1 back means truncation.
    hits = [make_gh_hit(fullName=f"o/r{i}") for i in range(4)]

    def runner(cmd):
        return (0, json.dumps(hits), "")

    out = run_searches([_q()], runner, limit=3, sleep=lambda s: None)
    assert out[0]["truncated"] is True
    assert len(out[0]["hits"]) == 3  # kept results are capped at the limit


def test_truncated_false_when_exactly_limit_results_exist():
    # Exactly `limit` results with no more available must NOT be flagged truncated.
    hits = [make_gh_hit(fullName=f"o/r{i}") for i in range(3)]

    def runner(cmd):
        return (0, json.dumps(hits), "")

    out = run_searches([_q()], runner, limit=3, sleep=lambda s: None)
    assert out[0]["truncated"] is False
    assert len(out[0]["hits"]) == 3


def test_search_fetches_one_more_than_limit_to_detect_truncation():
    seen = []

    def runner(cmd):
        seen.append(cmd)
        return (0, "[]", "")

    run_searches([_q()], runner, limit=10, sleep=lambda s: None)
    assert seen[0][seen[0].index("--limit") + 1] == "11"


def test_truncated_false_when_hits_below_limit():
    def runner(cmd):
        return (0, json.dumps([make_gh_hit()]), "")

    out = run_searches([_q()], runner, limit=3, sleep=lambda s: None)
    assert out[0]["truncated"] is False


def test_unparseable_stdout_is_captured_as_error():
    def runner(cmd):
        return (0, "not json", "")

    out = run_searches([_q()], runner, sleep=lambda s: None)
    assert out[0]["error"] and out[0]["hits"] == []


def test_throttle_sleeps_between_queries_but_not_before_first():
    sleeps = []

    def runner(cmd):
        return (0, "[]", "")

    run_searches([_q(qid="a"), _q(qid="b"), _q(qid="c")], runner, sleep=sleeps.append)
    assert len(sleeps) == 2
    assert all(s >= 2.0 for s in sleeps)  # 30/min => >= 2s apart


def test_no_throttle_before_first_real_search_after_leading_malformed():
    # A leading malformed entry makes no gh call, so it must not trigger a sleep
    # before the first real search (the throttle spaces REAL requests, not loop steps).
    sleeps = []
    bad = {"id": "q0", "family": "narrow"}  # missing 'query' -> recorded, never run

    def runner(cmd):
        return (0, "[]", "")

    run_searches([bad, _q(qid="a"), _q(qid="b")], runner, sleep=sleeps.append)
    assert len(sleeps) == 1  # only between the two real searches


def test_preflight_auth_reports_when_logged_out():
    msg = preflight_auth(lambda cmd: (1, "", "not logged in"))
    assert msg is not None and "not logged in" in msg


def test_preflight_auth_ok_when_logged_in():
    seen = []

    def runner(cmd):
        seen.append(cmd)
        return (0, "ok", "")

    assert preflight_auth(runner) is None
    assert seen[0][:3] == ["gh", "auth", "status"]


def test_runner_oserror_is_recorded_and_does_not_abort_the_rest():
    def runner(cmd):
        if "first query" in cmd:
            raise OSError(24, "Too many open files")
        return (0, json.dumps([make_gh_hit()]), "")

    queries = [_q(qid="q1", query="first query"), _q(qid="q2", query="second query")]
    out = run_searches(queries, runner, sleep=lambda s: None)
    assert [r["query_id"] for r in out] == ["q1", "q2"]
    assert out[0]["hits"] == [] and "Too many open files" in out[0]["error"]
    assert out[1]["error"] is None and len(out[1]["hits"]) == 1


def test_default_runner_maps_oserror_to_failed_call(monkeypatch):
    def fake_run(cmd, **kw):
        raise OSError("boom")

    monkeypatch.setattr(subprocess, "run", fake_run)
    rc, _out, err = default_runner(["gh"])
    assert rc != 0 and "boom" in err


def test_malformed_query_entry_is_recorded_and_does_not_abort_the_rest():
    def runner(cmd):
        return (0, json.dumps([make_gh_hit()]), "")

    bad = {"id": "q1", "family": "narrow", "search_type": "repos"}  # no 'query'
    out = run_searches([bad, _q(qid="q2")], runner, sleep=lambda s: None)
    assert len(out) == 2
    assert out[0]["hits"] == [] and out[0]["error"]
    assert out[0]["query_id"] == "q1"
    assert out[1]["error"] is None and len(out[1]["hits"]) == 1


def test_query_entry_missing_id_and_family_or_not_a_dict_still_records_an_error():
    out = run_searches([{"query": "x"}, "not-a-dict", _q(qid="q3")],
                       lambda cmd: (0, "[]", ""), sleep=lambda s: None)
    assert len(out) == 3
    assert out[0]["error"] and out[1]["error"]
    assert out[2]["error"] is None


def _run_main(tmp_path, content, monkeypatch):
    monkeypatch.setattr(search, "preflight_auth", lambda runner: None)
    plan = tmp_path / "queries.json"
    plan.write_text(content)
    return search.main([str(plan), "-o", str(tmp_path / "o.json")])


def test_main_rejects_plan_that_is_a_bare_list(tmp_path, capsys, monkeypatch):
    assert _run_main(tmp_path, "[]", monkeypatch) != 0
    assert "malformed plan" in capsys.readouterr().err


def test_main_rejects_plan_without_queries_key(tmp_path, capsys, monkeypatch):
    assert _run_main(tmp_path, '{"other": 1}', monkeypatch) != 0
    assert "malformed plan" in capsys.readouterr().err


def test_main_rejects_plan_whose_queries_is_not_a_list(tmp_path, capsys, monkeypatch):
    assert _run_main(tmp_path, '{"queries": "x"}', monkeypatch) != 0
    assert "malformed plan" in capsys.readouterr().err


def test_main_missing_plan_file_is_clean_error(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(search, "preflight_auth", lambda runner: None)
    missing = tmp_path / "nope.json"
    assert search.main([str(missing), "-o", str(tmp_path / "o.json")]) == 2
    err = capsys.readouterr().err
    assert str(missing) in err and "Traceback" not in err


def test_main_corrupt_plan_file_is_clean_error(tmp_path, capsys, monkeypatch):
    assert _run_main(tmp_path, "{not json", monkeypatch) == 2
    err = capsys.readouterr().err
    assert "queries.json" in err and "Traceback" not in err


def test_main_non_utf8_plan_file_is_clean_error(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(search, "preflight_auth", lambda runner: None)
    plan = tmp_path / "queries.json"
    plan.write_bytes(b"\xff\xfe\x00bad")
    assert search.main([str(plan), "-o", str(tmp_path / "o.json")]) == 2
    assert str(plan) in capsys.readouterr().err


def test_non_string_query_fields_are_recorded_as_malformed_not_crash():
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return (0, "[]", "")

    bad = [
        {"id": 7, "family": "narrow", "query": "x"},
        {"id": "q2", "family": None, "query": "x"},
        {"id": "q3", "family": "narrow", "query": ""},
        {"id": "q4", "family": "narrow", "query": ["x"]},
    ]
    out = run_searches(bad + [_q(qid="ok")], runner, sleep=lambda s: None)
    assert len(out) == 5 and len(calls) == 1
    for rec in out[:4]:
        assert rec["hits"] == [] and rec["error"] and "malformed" in rec["error"]
        assert isinstance(rec["query_id"], str) and isinstance(rec["family"], str)
    assert out[4]["error"] is None


def test_default_runner_sets_timeout_and_maps_expiry_to_failed_call(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw)
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    monkeypatch.setattr(subprocess, "run", fake_run)
    rc, _out, err = default_runner(["gh", "search", "repos", "--", "x"])
    assert seen["timeout"] == search.GH_TIMEOUT_SECONDS
    assert rc == 124 and "timeout" in err.lower()


def test_duplicate_query_id_is_recorded_as_an_error_not_silently_merged():
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return (0, json.dumps([make_gh_hit()]), "")

    out = run_searches([_q(qid="q1", query="one"), _q(qid="q2", query="two"), _q(qid="q1", query="three")],
                       runner, sleep=lambda s: None)
    assert [r["query_id"] for r in out] == ["q1", "q2", "q1"]  # input order and count preserved
    assert out[0]["error"] is None and out[1]["error"] is None
    assert out[2]["hits"] == [] and "duplicate" in out[2]["error"].lower() and "q1" in out[2]["error"]
    assert len(calls) == 2  # the duplicate never runs gh


def test_gh_timeout_constant_is_a_module_level_constant_defined_before_the_runner():
    import inspect
    src = inspect.getsource(search)
    assert src.index("GH_TIMEOUT_SECONDS =") < src.index("def build_gh_command")

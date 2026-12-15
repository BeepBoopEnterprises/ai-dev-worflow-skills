import json
from pathlib import Path

import pytest

from factories import make_gh_hit, make_graded, make_graded_repo
import _run
import build_corpus as bc
from build_corpus import (
    build_corpus,
    ordering_score,
    render_corpus_md,
    render_graded_md,
    main,
)
from validate import validate_corpus, validate_graded

TEMPLATES = Path(__file__).resolve().parent.parent / "templates"


def RAW(qid, fam, *hits):
    return {"query_id": qid, "family": fam, "search_type": "repos", "hits": list(hits), "truncated": False, "error": None}


def CODE_RAW(qid, fam, *hits):
    return {"query_id": qid, "family": fam, "search_type": "code", "hits": list(hits), "truncated": False, "error": None}


def make_code_hit(name_with_owner="code/only", **overrides):
    base = {
        "path": "src/main.py",
        "repository": {"nameWithOwner": name_with_owner, "url": f"https://github.com/{name_with_owner}"},
        "sha": "abc123",
        "url": f"https://github.com/{name_with_owner}/blob/abc123/src/main.py",
    }
    return {**base, **overrides}


def FETCH(name):
    return "line1\nline2"


def test_output_is_schema_valid():
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit())], FETCH, goal="g", components=["c"])
    assert validate_corpus(doc) == []
    assert doc["goal"] == "g" and doc["components"] == ["c"]


def test_gh_fields_are_mapped_to_corpus_fields():
    hit = make_gh_hit(
        fullName="a/b", stargazersCount=42, isArchived=True, isFork=True,
        pushedAt="2026-01-02T00:00:00Z", createdAt="2020-03-04T00:00:00Z",
        url="https://github.com/a/b", language="Go", description="d",
    )
    doc = build_corpus([RAW("q1", "narrow", hit)], FETCH, goal="g", components=[])
    repo = doc["repos"][0]
    assert repo["full_name"] == "a/b"
    assert repo["stars"] == 42
    assert repo["archived"] is True and repo["is_fork"] is True
    assert repo["pushed_at"] == "2026-01-02T00:00:00Z"
    assert repo["created_at"] == "2020-03-04T00:00:00Z"
    assert repo["url"] == "https://github.com/a/b"
    assert repo["language"] == "Go" and repo["description"] == "d"
    assert repo["license"] == "mit"
    assert repo["topics"] == []
    assert repo["status"] == "gathered_only"
    assert repo["readme_snippet"] == "line1\nline2"


def test_null_license_maps_to_none_and_stays_valid():
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit(license=None))], FETCH, goal="g", components=[])
    assert doc["repos"][0]["license"] is None
    assert validate_corpus(doc) == []


def test_dedup_unions_matched_queries_across_families():
    h = make_gh_hit(fullName="a/b")
    doc = build_corpus([RAW("q1", "narrow", h), RAW("q2", "broad", h)], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 1
    repo = [r for r in doc["repos"] if r["full_name"] == "a/b"][0]
    assert sorted(repo["matched_queries"]) == ["q1", "q2"] and set(repo["matched_families"]) == {"narrow", "broad"}


def test_same_query_hitting_twice_is_not_double_counted():
    h = make_gh_hit(fullName="a/b")
    doc = build_corpus([RAW("q1", "narrow", h, h)], FETCH, goal="g", components=[])
    assert doc["repos"][0]["matched_queries"] == ["q1"]
    assert doc["repos"][0]["matched_families"] == ["narrow"]


def test_no_repo_is_ever_dropped():
    hits = [make_gh_hit(fullName=f"o/r{i}") for i in range(20)]
    doc = build_corpus([RAW("q1", "narrow", *hits)], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 20  # ordering never discards


def test_low_signal_repos_are_kept_not_filtered():
    junk = make_gh_hit(fullName="junk/old", stargazersCount=0, isArchived=True, isFork=True,
                       pushedAt="2010-01-01T00:00:00Z", description=None, license=None)
    doc = build_corpus([RAW("q1", "narrow", junk)], FETCH, goal="g", components=[])
    assert [r["full_name"] for r in doc["repos"]] == ["junk/old"]


def test_many_matches_outranks_lone_high_star():
    popular = make_gh_hit(fullName="pop/repo", stargazersCount=9000)
    niche = make_gh_hit(fullName="niche/repo", stargazersCount=3)
    doc = build_corpus([RAW("q1", "narrow", popular), RAW("q2", "broad", niche), RAW("q3", "component", niche)],
                       FETCH, goal="g", components=[])
    scores = {r["full_name"]: r["ordering_score"] for r in doc["repos"]}
    assert scores["niche/repo"] > scores["pop/repo"]


def test_repos_are_sorted_by_score_descending():
    popular = make_gh_hit(fullName="pop/repo", stargazersCount=9000)
    niche = make_gh_hit(fullName="niche/repo", stargazersCount=3)
    doc = build_corpus([RAW("q1", "narrow", popular), RAW("q2", "broad", niche), RAW("q3", "component", niche)],
                       FETCH, goal="g", components=[])
    assert [r["full_name"] for r in doc["repos"]] == ["niche/repo", "pop/repo"]


def test_missing_readme_yields_empty_snippet_not_crash():
    def boom(name):
        raise RuntimeError("404")
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit(fullName="a/b"))], boom, goal="g", components=[])
    assert doc["repos"][0]["readme_snippet"] == ""


def test_non_string_readme_yields_empty_snippet():
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit())], lambda n: None, goal="g", components=[])
    assert doc["repos"][0]["readme_snippet"] == ""


def test_readme_snippet_is_truncated_to_first_100_lines():
    big = "\n".join(f"l{i}" for i in range(500))
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit())], lambda n: big, goal="g", components=[])
    assert doc["repos"][0]["readme_snippet"].splitlines() == [f"l{i}" for i in range(100)]


def test_errored_record_with_no_hits_contributes_nothing():
    rec = {"query_id": "q1", "family": "narrow", "search_type": "repos", "hits": [], "truncated": False, "error": "boom"}
    doc = build_corpus([rec, RAW("q2", "broad", make_gh_hit())], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 1
    assert validate_corpus(doc) == []


def test_queries_list_records_each_raw_record():
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit()), CODE_RAW("q2", "code", make_code_hit())],
                       FETCH, goal="g", components=[])
    assert [q["query_id"] for q in doc["queries"]] == ["q1", "q2"]
    assert validate_corpus(doc) == []


# --- code-search hits ---

def test_code_hit_produces_valid_corpus_entry():
    doc = build_corpus([CODE_RAW("c1", "code", make_code_hit("code/only"))], FETCH, goal="g", components=[])
    assert validate_corpus(doc) == []
    repo = doc["repos"][0]
    assert repo["full_name"] == "code/only"
    assert repo["url"] == "https://github.com/code/only"
    assert repo["stars"] == 0
    assert repo["pushed_at"] == "" and repo["created_at"] == ""
    assert repo["language"] is None and repo["license"] is None and repo["description"] is None
    assert repo["archived"] is False and repo["is_fork"] is False and repo["topics"] == []
    assert repo["matched_queries"] == ["c1"] and repo["matched_families"] == ["code"]
    assert repo["status"] == "gathered_only"


def test_code_and_repo_hit_for_same_repo_dedup_to_one_without_clobbering_metadata():
    rich = make_gh_hit(fullName="a/b", stargazersCount=777, language="Rust")
    code = make_code_hit("a/b")
    # code record first, so the sparse entry exists before the rich one arrives
    doc = build_corpus([CODE_RAW("c1", "code", code), RAW("q1", "narrow", rich)], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 1
    repo = doc["repos"][0]
    assert repo["stars"] == 777 and repo["language"] == "Rust" and repo["license"] == "mit"
    assert sorted(repo["matched_queries"]) == ["c1", "q1"]
    assert set(repo["matched_families"]) == {"code", "narrow"}
    # and the other order
    doc2 = build_corpus([RAW("q1", "narrow", rich), CODE_RAW("c1", "code", code)], FETCH, goal="g", components=[])
    assert len(doc2["repos"]) == 1 and doc2["repos"][0]["stars"] == 777


def test_code_hit_falls_back_to_full_name_then_name():
    h1 = {"path": "p", "repository": {"fullName": "x/y", "url": "https://github.com/x/y"}, "sha": "s", "url": "u"}
    h2 = {"path": "p", "repository": {"name": "x/z"}, "sha": "s", "url": "u"}
    doc = build_corpus([CODE_RAW("c1", "code", h1, h2)], FETCH, goal="g", components=[])
    assert sorted(r["full_name"] for r in doc["repos"]) == ["x/y", "x/z"]
    assert validate_corpus(doc) == []


def test_bare_repository_name_is_not_used_as_full_name():
    h1 = {"path": "p", "repository": {"name": "utils"}, "sha": "s", "url": "https://github.com/a/utils/blob/s/p"}
    h2 = {"path": "p", "repository": {"name": "utils"}, "sha": "s", "url": "https://github.com/b/utils/blob/s/p"}
    doc = build_corpus([CODE_RAW("c1", "code", h1, h2)], FETCH, goal="g", components=[])
    assert sorted(r["full_name"] for r in doc["repos"]) == ["a/utils", "b/utils"]
    assert validate_corpus(doc) == []


def test_dedup_is_case_insensitive_and_keeps_richest_original_case():
    code = make_code_hit("Owner/Repo")
    rich = make_gh_hit(fullName="owner/repo", stargazersCount=5)
    doc = build_corpus([CODE_RAW("c1", "code", code), RAW("q1", "narrow", rich)], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 1
    assert doc["repos"][0]["full_name"] == "owner/repo"  # richest entry's casing
    assert doc["repos"][0]["matched_queries"] == ["c1", "q1"]
    doc2 = build_corpus(
        [RAW("q1", "narrow", make_gh_hit(fullName="Acme/Widget")), RAW("q2", "broad", make_gh_hit(fullName="acme/widget"))],
        FETCH, goal="g", components=[],
    )
    assert len(doc2["repos"]) == 1
    assert doc2["repos"][0]["full_name"] == "Acme/Widget"  # first entry's casing
    assert doc2["repos"][0]["matched_queries"] == ["q1", "q2"]


def test_code_hit_with_no_repository_identifier_does_not_crash():
    h = {"path": "p", "repository": {}, "sha": "s", "url": "https://github.com/q/w/blob/s/p"}
    doc = build_corpus([CODE_RAW("c1", "code", h)], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 1
    assert validate_corpus(doc) == []
    assert doc["repos"][0]["full_name"]  # some identifier was recorded


def test_code_hit_with_no_usable_fields_does_not_crash():
    doc = build_corpus([CODE_RAW("c1", "code", {"path": "p"})], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 1
    assert validate_corpus(doc) == []


def test_code_hit_url_with_trailing_punctuation_is_bounded_to_name_charset():
    # Trailing punctuation in the URL must not bleed into the derived full_name.
    h = {"path": "p", "repository": {}, "sha": "s", "url": "https://github.com/owner/repo)x"}
    doc = build_corpus([CODE_RAW("c1", "code", h)], FETCH, goal="g", components=[])
    assert len(doc["repos"]) == 1
    assert doc["repos"][0]["full_name"] == "owner/repo"
    assert validate_corpus(doc) == []


# --- ordering_score ---

def _repo(**kw):
    base = {"stars": 10, "pushed_at": "2026-11-01T12:00:00Z", "matched_queries": ["q1"]}
    return {**base, **kw}


def test_ordering_score_monotonic_in_match_count():
    assert ordering_score(_repo(matched_queries=["a", "b"])) > ordering_score(_repo(matched_queries=["a"]))


def test_ordering_score_monotonic_in_recency():
    recent = ordering_score(_repo(pushed_at="2026-12-01T00:00:00Z"))
    old = ordering_score(_repo(pushed_at="2018-12-01T00:00:00Z"))
    assert recent > old


def test_ordering_score_stars_are_a_weak_term():
    more_stars = ordering_score(_repo(stars=100000))
    fewer_stars = ordering_score(_repo(stars=0))
    assert more_stars > fewer_stars
    one_more_match = ordering_score(_repo(stars=0, matched_queries=["a", "b"]))
    assert one_more_match > more_stars


def test_ordering_score_handles_missing_pushed_at():
    assert isinstance(ordering_score(_repo(pushed_at="")), float)
    assert isinstance(ordering_score(_repo(pushed_at="not-a-date")), float)


# --- rendering ---

def test_render_corpus_md_lists_every_repo():
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit(fullName="a/b"), make_gh_hit(fullName="c/d"))],
                       FETCH, goal="Ship it", components=["parse"])
    md = render_corpus_md(doc, (TEMPLATES / "corpus.md.tmpl").read_text())
    assert "Ship it" in md
    assert "a/b" in md and "c/d" in md
    assert "https://github.com/octo/widget" in md
    assert "${" not in md


def test_render_corpus_md_escapes_pipes_in_table_cells():
    hit = make_gh_hit(fullName="a/b", description="x | y\nz")
    doc = build_corpus([RAW("q1", "narrow", hit)], FETCH, goal="g", components=[])
    md = render_corpus_md(doc, (TEMPLATES / "corpus.md.tmpl").read_text())
    row = [ln for ln in md.splitlines() if "a/b" in ln][0]
    assert "x \\| y z" in row


def test_render_corpus_md_neutralizes_markdown_links_in_description():
    # A repo description is attacker-controlled; it must not render as a live link.
    hit = make_gh_hit(fullName="a/b", description="click ](http://evil.example) now")
    doc = build_corpus([RAW("q1", "narrow", hit)], FETCH, goal="g", components=[])
    md = render_corpus_md(doc, (TEMPLATES / "corpus.md.tmpl").read_text())
    row = [ln for ln in md.splitlines() if "a/b" in ln][0]
    assert "](http://evil.example)" not in row  # the injected link syntax is escaped
    assert "\\]\\(http://evil.example\\)" in row
    assert "[a/b](" in row  # the real repo-link cell is still a live, unescaped link


def test_text_cell_doubles_backslashes_so_escaping_cannot_be_bypassed():
    # A backslash-laden payload must not re-activate markdown delimiters: the
    # backslash is doubled first, so the added escape always binds to the delimiter.
    assert bc._text_cell(r"\](x)") == r"\\\]\(x\)"
    assert bc._text_cell("[a](b)") == r"\[a\]\(b\)"
    assert bc._text_cell(r"a\b") == r"a\\b"


def test_render_graded_md_groups_by_grade_and_includes_reuse_plan():
    doc = make_graded()
    doc["repos"] = [
        make_graded_repo(full_name="w/whole", grade="solves_whole", reuse_plan="Depend on it."),
        make_graded_repo(full_name="n/none", grade="not_useful", reuse_plan=None, relevance="Unrelated."),
    ]
    assert validate_graded(doc) == []
    md = render_graded_md(doc, (TEMPLATES / "graded.md.tmpl").read_text())
    assert "w/whole" in md and "n/none" in md
    assert "Depend on it." in md
    assert "Unrelated." in md
    assert md.index("w/whole") < md.index("n/none")  # solves_whole section precedes not_useful
    assert "${" not in md


# --- CLI ---

def test_main_writes_corpus_json_and_md(tmp_path):
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps([RAW("q1", "narrow", make_gh_hit(fullName="a/b"))]))
    out = tmp_path / "out"
    rc = main(["build_corpus.py", str(raw), "--out-dir", str(out), "--goal", "g",
               "--component", "c", "--no-readme"])
    assert rc == 0
    doc = json.loads((out / "corpus.json").read_text())
    assert validate_corpus(doc) == []
    assert doc["repos"][0]["readme_snippet"] == ""
    assert "a/b" in (out / "corpus.md").read_text()


def test_main_graded_mode_validates_and_renders(tmp_path):
    g = tmp_path / "graded.json"
    g.write_text(json.dumps(make_graded()))
    out = tmp_path / "out"
    rc = main(["build_corpus.py", "--graded", str(g), "--out-dir", str(out)])
    assert rc == 0
    assert "octo/widget" in (out / "graded.md").read_text()


def test_main_graded_mode_rejects_invalid_graded(tmp_path, capsys):
    bad = make_graded()
    bad["repos"][0]["grade"] = "bogus"
    g = tmp_path / "graded.json"
    g.write_text(json.dumps(bad))
    out = tmp_path / "out"
    rc = main(["build_corpus.py", "--graded", str(g), "--out-dir", str(out)])
    assert rc == 1
    assert not (out / "graded.md").exists()


def test_render_graded_md_handles_not_useful_repo_with_reuse_plan_key_absent():
    repo = make_graded_repo(full_name="n/none", grade="not_useful", relevance="Unrelated.")
    del repo["reuse_plan"]  # validate_graded accepts an omitted key, not just null
    doc = make_graded()
    doc["repos"] = [repo]
    assert validate_graded(doc) == []
    md = render_graded_md(doc, (TEMPLATES / "graded.md.tmpl").read_text())
    assert "n/none" in md and "Reuse plan: n/a" in md


def test_main_graded_mode_renders_not_useful_repo_without_reuse_plan_key(tmp_path):
    repo = make_graded_repo(full_name="n/none", grade="not_useful")
    del repo["reuse_plan"]
    doc = make_graded()
    doc["repos"] = [repo]
    g = tmp_path / "graded.json"
    g.write_text(json.dumps(doc))
    out = tmp_path / "out"
    assert main(["build_corpus.py", "--graded", str(g), "--out-dir", str(out)]) == 0
    assert "n/none" in (out / "graded.md").read_text()


def test_main_graded_missing_file_is_clean_error(tmp_path, capsys):
    missing = tmp_path / "nope.json"
    rc = main(["build_corpus.py", "--graded", str(missing), "--out-dir", str(tmp_path / "out")])
    assert rc != 0
    assert str(missing) in capsys.readouterr().err


def test_main_graded_corrupt_json_is_clean_error(tmp_path, capsys):
    g = tmp_path / "graded.json"
    g.write_text("{not json")
    rc = main(["build_corpus.py", "--graded", str(g), "--out-dir", str(tmp_path / "out")])
    assert rc != 0
    assert str(g) in capsys.readouterr().err


def test_main_raw_hits_missing_file_is_clean_error(tmp_path, capsys):
    missing = tmp_path / "nope.json"
    rc = main(["build_corpus.py", str(missing), "--out-dir", str(tmp_path / "out")])
    assert rc != 0
    assert str(missing) in capsys.readouterr().err


def test_main_raw_hits_corrupt_json_is_clean_error(tmp_path, capsys):
    raw = tmp_path / "raw.json"
    raw.write_text("[1, 2")
    rc = main(["build_corpus.py", str(raw), "--out-dir", str(tmp_path / "out")])
    assert rc != 0
    assert str(raw) in capsys.readouterr().err


def test_unresolved_code_hit_does_not_trigger_readme_fetch():
    calls = []

    def fetcher(name):
        calls.append(name)
        return "readme"

    unresolved = {"path": "p", "repository": {}, "sha": "s", "url": "not-a-github-url"}
    doc = build_corpus([CODE_RAW("c1", "code", unresolved), CODE_RAW("c2", "code", make_code_hit("real/repo"))],
                       fetcher, goal="g", components=[])
    unresolved_entries = [r for r in doc["repos"] if r["full_name"].startswith("unresolved:")]
    assert len(unresolved_entries) == 1 and unresolved_entries[0]["readme_snippet"] == ""
    assert calls == ["real/repo"]


def test_code_hit_url_with_dot_git_suffix_yields_clean_full_name():
    h = {"path": "p", "repository": {}, "sha": "s", "url": "https://github.com/owner/repo.git"}
    doc = build_corpus([CODE_RAW("c1", "code", h)], FETCH, goal="g", components=[])
    assert [r["full_name"] for r in doc["repos"]] == ["owner/repo"]


def test_default_readme_fetcher_skips_invalid_full_names(monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        raise AssertionError("gh must not be called for an invalid full_name")

    monkeypatch.setattr(_run.subprocess, "run", fake_run)
    for bad in ("unresolved:https://x", "owner/repo.git", "../etc/passwd", "-x/y", "a/b/c", "noslash", ""):
        assert bc.default_readme_fetcher(bad) == ""
    assert calls == []


def test_default_readme_fetcher_fetches_valid_full_name(monkeypatch):
    seen = []

    class P:
        returncode, stdout, stderr = 0, "# hi", ""

    monkeypatch.setattr(_run.subprocess, "run", lambda cmd, **kw: seen.append((cmd, kw)) or P())
    assert bc.default_readme_fetcher("octo/widget") == "# hi"
    cmd, kw = seen[0]
    assert cmd[2] == "repos/octo/widget/readme" and kw["timeout"] == 60


def test_default_readme_fetcher_returns_empty_on_gh_failure(monkeypatch):
    class P:
        returncode, stdout, stderr = 1, "partial", "HTTP 404"

    monkeypatch.setattr(_run.subprocess, "run", lambda cmd, **kw: P())
    assert bc.default_readme_fetcher("octo/widget") == ""


def test_default_readme_fetcher_returns_empty_when_gh_missing(monkeypatch):
    def boom(cmd, **kw):
        raise FileNotFoundError("gh")

    monkeypatch.setattr(_run.subprocess, "run", boom)
    assert bc.default_readme_fetcher("octo/widget") == ""


def _record_text_io(monkeypatch):
    """Record the encoding every Path.read_text/write_text call is given."""
    seen = []
    orig_w, orig_r = Path.write_text, Path.read_text

    def w(self, data, *a, **kw):
        seen.append(("w", self.name, kw.get("encoding") or (a[0] if a else None)))
        return orig_w(self, data, *a, **kw)

    def r(self, *a, **kw):
        seen.append(("r", self.name, kw.get("encoding") or (a[0] if a else None)))
        return orig_r(self, *a, **kw)

    monkeypatch.setattr(Path, "write_text", w)
    monkeypatch.setattr(Path, "read_text", r)
    return seen


def test_corpus_mode_passes_utf8_encoding_explicitly_for_outputs_and_template(tmp_path, monkeypatch):
    # Asserts the explicit encoding argument, not locale behavior: a call without
    # encoding= would use the platform default (ASCII under LANG=C) and break on non-ASCII.
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps([RAW("q1", "narrow", make_gh_hit(description="café 漢字"))]), encoding="utf-8")
    out = tmp_path / "out"
    seen = _record_text_io(monkeypatch)
    assert main(["build_corpus.py", str(raw), "--out-dir", str(out), "--no-readme"]) == 0
    for kind, name, enc in seen:
        if name in ("corpus.md", "corpus.json", "corpus.md.tmpl"):
            assert enc == "utf-8", (kind, name, enc)
    assert any(n == "corpus.md" for _k, n, _e in seen) and any(n == "corpus.md.tmpl" for _k, n, _e in seen)
    assert "café 漢字" in (out / "corpus.md").read_text(encoding="utf-8")


def test_graded_mode_passes_utf8_encoding_explicitly_for_output_and_template(tmp_path, monkeypatch):
    g = tmp_path / "graded.json"
    g.write_text(json.dumps(make_graded(relevance="café 漢字"), ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "out"
    seen = _record_text_io(monkeypatch)
    assert main(["build_corpus.py", "--graded", str(g), "--out-dir", str(out)]) == 0
    for kind, name, enc in seen:
        if name in ("graded.md", "graded.md.tmpl"):
            assert enc == "utf-8", (kind, name, enc)
    assert any(n == "graded.md" for _k, n, _e in seen) and any(n == "graded.md.tmpl" for _k, n, _e in seen)
    assert "café 漢字" in (out / "graded.md").read_text(encoding="utf-8")


# --- metadata_complete ---

def test_repo_search_hit_is_metadata_complete_and_code_only_hit_is_not():
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit(fullName="a/b")),
                        CODE_RAW("c1", "code", make_code_hit("c/d"))], FETCH, goal="g", components=[])
    by = {r["full_name"]: r for r in doc["repos"]}
    assert by["a/b"]["metadata_complete"] is True
    assert by["c/d"]["metadata_complete"] is False
    assert validate_corpus(doc) == []


def test_repo_search_hit_upgrades_code_only_entry_to_metadata_complete_in_either_order():
    rich, code = make_gh_hit(fullName="a/b", stargazersCount=9), make_code_hit("a/b")
    for raws in ([CODE_RAW("c1", "code", code), RAW("q1", "narrow", rich)],
                 [RAW("q1", "narrow", rich), CODE_RAW("c1", "code", code)]):
        doc = build_corpus(raws, FETCH, goal="g", components=[])
        assert len(doc["repos"]) == 1
        assert doc["repos"][0]["metadata_complete"] is True and doc["repos"][0]["stars"] == 9


def test_render_corpus_md_marks_code_only_rows_metadata_incomplete():
    doc = build_corpus([RAW("q1", "narrow", make_gh_hit(fullName="a/b")),
                        CODE_RAW("c1", "code", make_code_hit("c/d"))], FETCH, goal="g", components=[])
    md = render_corpus_md(doc, (TEMPLATES / "corpus.md.tmpl").read_text())
    code_row = [ln for ln in md.splitlines() if "c/d" in ln][0]
    rich_row = [ln for ln in md.splitlines() if "a/b" in ln][0]
    assert "metadata incomplete" in code_row and "unknown" in code_row.lower()
    assert "metadata incomplete" not in rich_row
    assert "${" not in md


def test_render_graded_md_marks_metadata_incomplete_repo_unknown_not_zero():
    doc = make_graded()
    doc["repos"] = [make_graded_repo(full_name="c/d", metadata_complete=False, stars=0, pushed_at="", license=None),
                    make_graded_repo(full_name="a/b")]
    assert validate_graded(doc) == []
    md = render_graded_md(doc, (TEMPLATES / "graded.md.tmpl").read_text())
    section = md.split("### c/d")[1].split("###")[0]
    assert "metadata incomplete" in section and "Stars: 0" not in section
    assert "metadata incomplete" not in md.split("### a/b")[1]


# --- robustness ---

@pytest.mark.parametrize("raw", [
    "not-a-list", {"query_id": "q1"}, [None], ["str"], [42], [[1]],
    [{"query_id": "q1", "family": "f", "search_type": "repos", "hits": "oops"}],
    [{"query_id": "q1", "family": "f", "search_type": "repos", "hits": {"a": 1}}],
    [RAW("q1", "narrow", "not-a-dict")],
    [RAW("q1", "narrow", make_gh_hit(), None)],
    [CODE_RAW("c1", "code", ["x"])],
])
def test_malformed_raw_records_raise_a_clean_value_error(raw):
    with pytest.raises(ValueError) as ei:
        build_corpus(raw, FETCH, goal="g", components=[])
    assert "raw" in str(ei.value).lower()


def test_main_reports_malformed_raw_records_without_traceback(tmp_path, capsys):
    raw = tmp_path / "raw.json"
    raw.write_text(json.dumps(["not-a-dict"]), encoding="utf-8")
    rc = main(["build_corpus.py", str(raw), "--out-dir", str(tmp_path / "out"), "--no-readme"])
    err = capsys.readouterr().err
    assert rc == 2 and "Traceback" not in err and "raw.json" in err


def test_null_hits_are_treated_as_no_hits():
    doc = build_corpus([{"query_id": "q1", "family": "f", "search_type": "repos", "hits": None,
                         "truncated": False, "error": "boom"}], FETCH, goal="g", components=[])
    assert doc["repos"] == [] and doc["queries"][0]["hit_count"] == 0


def test_unidentifiable_code_hits_stay_distinct():
    a = {"path": "", "repository": {}, "sha": "s1"}
    b = {"repository": None, "sha": "s2"}
    doc = build_corpus([CODE_RAW("c1", "code", a, b)], FETCH, goal="g", components=[])
    names = sorted(r["full_name"] for r in doc["repos"])
    assert len(names) == 2 and len(set(names)) == 2
    assert all(n.startswith("unresolved:") for n in names)
    assert validate_corpus(doc) == []


def test_same_path_unidentifiable_code_hits_stay_distinct():
    a = {"path": "src/main.py", "repository": {}, "sha": "s1"}
    b = {"path": "src/main.py", "repository": {}, "sha": "s2"}
    doc = build_corpus([CODE_RAW("c1", "code", a, b)], FETCH, goal="g", components=[])
    names = [r["full_name"] for r in doc["repos"]]
    assert len(names) == 2 and len(set(names)) == 2
    assert all(n.startswith("unresolved:src/main.py") for n in names)
    assert validate_corpus(doc) == []

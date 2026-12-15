import json

import pytest

from factories import make_corpus, make_graded, make_graded_repo, make_corpus_repo
from validate import main, validate_corpus, validate_graded


def test_valid_corpus_passes():
    assert validate_corpus(make_corpus()) == []


def test_missing_required_repo_field_fails():
    doc = make_corpus(repos=[{k: v for k, v in make_corpus_repo().items() if k != "full_name"}])
    assert any("full_name" in e for e in validate_corpus(doc))


def test_bad_status_enum_fails():
    doc = make_corpus(repos=[make_corpus_repo(status="maybe")])
    assert any("status" in e for e in validate_corpus(doc))


def test_ordering_score_must_be_number():
    doc = make_corpus(repos=[make_corpus_repo(ordering_score="high")])
    assert validate_corpus(doc)  # non-empty


def test_graded_requires_reuse_plan_unless_not_useful():
    assert any("reuse_plan" in e for e in validate_graded(make_graded(grade="solves_part", reuse_plan=None)))
    assert validate_graded(make_graded(grade="not_useful", reuse_plan=None)) == []


def test_default_graded_is_valid():
    assert validate_graded(make_graded()) == []


def test_graded_bad_grade_enum_fails():
    assert any("grade" in e for e in validate_graded(make_graded(grade="great")))


def test_graded_empty_reuse_plan_fails_unless_not_useful():
    assert validate_graded(make_graded(grade="solves_whole", reuse_plan="  "))


def test_boolean_is_not_a_valid_stars_or_score():
    assert validate_corpus(make_corpus(repos=[make_corpus_repo(stars=True)]))
    assert validate_corpus(make_corpus(repos=[make_corpus_repo(ordering_score=False)]))


def test_gh_hit_matches_real_gh_shape():
    from factories import make_gh_hit
    hit = make_gh_hit()
    assert "topics" not in hit
    assert isinstance(hit["license"], dict) and "key" in hit["license"]
    assert make_gh_hit(license=None)["license"] is None


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_ordering_score_is_rejected(bad):
    doc = make_corpus(repos=[make_corpus_repo(ordering_score=bad)])
    assert any("ordering_score" in e for e in validate_corpus(doc))


def test_main_missing_file_is_clean_error(tmp_path, capsys):
    rc = main(["validate.py", "corpus", str(tmp_path / "nope.json")])
    assert rc != 0
    assert "Traceback" not in capsys.readouterr().err


def test_main_invalid_json_is_clean_error(tmp_path, capsys):
    p = tmp_path / "bad.json"
    p.write_text("{not json", encoding="utf-8")
    rc = main(["validate.py", "corpus", str(p)])
    assert rc != 0
    assert "bad.json" in capsys.readouterr().err


def test_main_reads_utf8(tmp_path):
    doc = make_corpus(repos=[make_corpus_repo(description="caf\u00e9 \u2014 \u6f22\u5b57")])
    p = tmp_path / "ok.json"
    p.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    assert main(["validate.py", "corpus", str(p)]) == 0


# --- metadata_complete ---

def test_metadata_complete_is_a_required_bool():
    repo = {k: v for k, v in make_corpus_repo().items() if k != "metadata_complete"}
    assert any("metadata_complete" in e for e in validate_corpus(make_corpus(repos=[repo])))
    for bad in ("yes", 1, None):
        doc = make_corpus(repos=[make_corpus_repo(metadata_complete=bad)])
        assert any("metadata_complete" in e for e in validate_corpus(doc)), bad
    assert validate_corpus(make_corpus(repos=[make_corpus_repo(metadata_complete=False)])) == []


def test_factory_default_is_metadata_complete():
    assert make_corpus_repo()["metadata_complete"] is True


# --- validate_graded invariants ---

def test_graded_rejects_repo_that_is_not_qualified():
    doc = make_graded()
    doc["repos"][0]["status"] = "gathered_only"
    errs = validate_graded(doc)
    assert any("status" in e and "qualified" in e for e in errs)


def test_graded_rejects_duplicate_full_name_case_insensitively():
    doc = make_graded()
    doc["repos"] = [make_graded_repo(full_name="Octo/Widget"), make_graded_repo(full_name="octo/widget")]
    errs = validate_graded(doc)
    assert any("duplicate" in e.lower() and "full_name" in e for e in errs)


def test_graded_distinct_qualified_repos_are_valid():
    doc = make_graded()
    doc["repos"] = [make_graded_repo(full_name="a/b"), make_graded_repo(full_name="c/d")]
    assert validate_graded(doc) == []


def test_corpus_validation_still_allows_gathered_only_and_duplicates_are_not_its_concern():
    assert validate_corpus(make_corpus(repos=[make_corpus_repo(status="gathered_only")])) == []

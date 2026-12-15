"""Structure checks for SKILL.md: real guarantees only, tolerant of harmless rewrites."""
import pathlib
import re

SKILL = pathlib.Path(__file__).parents[1] / "SKILL.md"


def _text() -> str:
    return SKILL.read_text(encoding="utf-8")


def _frontmatter() -> str:
    m = re.match(r"---\n(.*?)\n---\n", _text(), re.DOTALL)
    assert m, "SKILL.md must open with a --- frontmatter block"
    return m.group(1)


def test_frontmatter_has_correct_name():
    assert re.search(r"^name:\s*build-vs-buy-github-repo-search\s*$", _frontmatter(), re.MULTILINE)


def test_frontmatter_description_lines_are_wrapped():
    assert all(len(line) <= 110 for line in _frontmatter().splitlines())


def test_documents_three_checkpoints_and_four_scripts():
    t = _text()
    for n in (1, 2, 3):
        assert re.search(rf"^#+ Checkpoint {n}\b", t, re.MULTILINE), f"Checkpoint {n} heading"
    for s in ["search.py", "build_corpus.py", "clone.py", "validate.py"]:
        assert s in t


def test_phases_appear_in_order():
    t = _text()
    positions = []
    for n in range(5):
        m = re.search(rf"^## Phase {n}\b", t, re.MULTILINE)
        assert m, f"Phase {n} heading missing"
        positions.append(m.start())
    assert positions == sorted(positions)


def test_states_static_only_readonly_and_docs_scratch_rules():
    t = _text().lower()
    assert "static" in t and "read-only" in t and "docs/scratch" in t


def test_states_cost_rules():
    t = _text().lower()
    assert "haiku" in t
    assert re.search(r"at most (about )?\d+", t), "a concurrency cap on subagents"


def test_records_discounted_repos_in_graded_json():
    t = _text().lower()
    assert "survivor" in t and "not_useful" in t and "graded.json" in t


def test_explains_metadata_complete_false_means_unknown():
    t = _text()
    assert "metadata_complete" in t
    assert re.search(r"metadata_complete[^\n]*false", t) and "unknown" in t.lower()

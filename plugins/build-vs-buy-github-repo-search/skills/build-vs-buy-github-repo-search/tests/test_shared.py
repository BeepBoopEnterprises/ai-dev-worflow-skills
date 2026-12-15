"""Tests for the shared helpers: _ghref (owner/name validation) and _run (process runner)."""
import subprocess

import pytest

import _ghref
import _run
import build_corpus
import clone
import search


@pytest.mark.parametrize("name", ["octo/widget", "org/.github", "a/b.c", "A-1/_x", "a/b-c_d.e"])
def test_valid_full_names(name):
    assert _ghref.is_valid_full_name(name)


@pytest.mark.parametrize("bad", [
    "", "noslash", "a/b/c", "../x", "a/.", "a/..", "a/...", "-x/y", "a/-b", "a/b.git", "a/.git",
    "a/b\n", "a /b", "a/b c", "unresolved:https://x", "a/--upload-pack=evil", "/a/b", "a/", "/b",
])
def test_invalid_full_names(bad):
    assert not _ghref.is_valid_full_name(bad)


def test_non_string_is_not_a_valid_full_name():
    assert not _ghref.is_valid_full_name(None) and not _ghref.is_valid_full_name(42)


def test_clone_and_build_corpus_share_the_one_canonical_validator():
    assert clone.is_valid_full_name is _ghref.is_valid_full_name
    assert build_corpus.is_valid_full_name is _ghref.is_valid_full_name


def test_search_and_clone_runners_come_from_the_shared_factory():
    assert search.Runner is _run.Runner and clone.Runner is _run.Runner


def _patch_run(monkeypatch, fake):
    monkeypatch.setattr(subprocess, "run", fake)


def test_make_runner_returns_rc_stdout_stderr(monkeypatch):
    class P:
        returncode, stdout, stderr = 3, "out", "err"

    _patch_run(monkeypatch, lambda cmd, **kw: P())
    assert _run.make_runner("tool", 5)(["tool"]) == (3, "out", "err")


def test_make_runner_passes_timeout_and_merges_env(monkeypatch):
    seen = {}

    class P:
        returncode, stdout, stderr = 0, "", ""

    _patch_run(monkeypatch, lambda cmd, **kw: seen.update(kw) or P())
    _run.make_runner("tool", 7, env={"X_FLAG": "1"})(["tool"])
    assert seen["timeout"] == 7 and seen["env"]["X_FLAG"] == "1" and "PATH" in seen["env"]
    seen.clear()
    _run.make_runner("tool", 7)(["tool"])
    assert seen["timeout"] == 7 and "env" not in seen


@pytest.mark.parametrize("exc,rc,needle", [
    (FileNotFoundError("x"), 127, "not found"),
    (OSError("boom"), 126, "boom"),
    (subprocess.TimeoutExpired("tool", 7), 124, "timeout"),
])
def test_make_runner_maps_failures_to_a_failed_call(monkeypatch, exc, rc, needle):
    def fake(cmd, **kw):
        raise exc

    _patch_run(monkeypatch, fake)
    got_rc, out, err = _run.make_runner("tool", 7)(["tool"])
    assert got_rc == rc and out == "" and needle in err.lower()

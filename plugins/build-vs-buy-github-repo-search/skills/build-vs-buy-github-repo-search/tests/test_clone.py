import os
import subprocess

import pytest

import clone
from clone import build_clone_command, clone_repos, default_runner


def test_shallow_uses_depth1_blobless(tmp_path):
    cmd = build_clone_command("a/b", "shallow", str(tmp_path / "a__b"))
    assert cmd[:2] == ["git", "clone"]
    assert "--depth=1" in cmd and "--filter=blob:none" in cmd and cmd[-1].endswith("a__b")
    assert "https://github.com/a/b" in cmd


def test_deep_has_history_but_blobless(tmp_path):
    dest = str(tmp_path / "a__b")
    cmd = build_clone_command("a/b", "deep", dest)
    assert cmd[:2] == ["git", "clone"]
    assert "--depth=1" not in cmd and "--filter=blob:none" in cmd
    assert "https://github.com/a/b" in cmd and cmd[-1] == dest


def test_unknown_tier_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        build_clone_command("a/b", "medium", str(tmp_path / "a__b"))


def test_clone_failure_is_recorded_not_raised(tmp_path):
    out = clone_repos([{"full_name": "a/b", "tier": "shallow"}], lambda c: (128, "", "not found"), dest_root=str(tmp_path))
    assert out[0]["ok"] is False and out[0]["error"] == "not found"
    assert out[0]["full_name"] == "a/b" and out[0]["tier"] == "shallow"


def test_success_is_recorded_with_dest_path(tmp_path):
    calls = []

    def runner(cmd):
        calls.append(cmd)
        return (0, "", "")

    out = clone_repos([{"full_name": "acme/widget", "tier": "deep"}], runner, dest_root=str(tmp_path))
    assert out == [
        {
            "full_name": "acme/widget",
            "tier": "deep",
            "path": os.path.join(str(tmp_path), "acme__widget"),
            "ok": True,
            "error": None,
        }
    ]
    assert calls[0][-1] == os.path.join(str(tmp_path), "acme__widget")


def test_one_failure_does_not_abort_the_others(tmp_path):
    def runner(cmd):
        return (128, "", "boom") if cmd[-1].endswith("bad__repo") else (0, "", "")

    sel = [
        {"full_name": "bad/repo", "tier": "shallow"},
        {"full_name": "good/repo", "tier": "shallow"},
    ]
    out = clone_repos(sel, runner, dest_root=str(tmp_path))
    assert [r["ok"] for r in out] == [False, True]
    assert [r["full_name"] for r in out] == ["bad/repo", "good/repo"]


def test_runner_oserror_is_recorded_not_raised(tmp_path):
    def runner(cmd):
        if cmd[-1].endswith("a__b"):
            raise FileNotFoundError("git")
        return (0, "", "")

    out = clone_repos(
        [{"full_name": "a/b", "tier": "shallow"}, {"full_name": "c/d", "tier": "shallow"}],
        runner,
        dest_root=str(tmp_path),
    )
    assert out[0]["ok"] is False and "git" in out[0]["error"]
    assert out[1]["ok"] is True


def test_failure_with_empty_stderr_still_has_error_text(tmp_path):
    out = clone_repos([{"full_name": "a/b", "tier": "shallow"}], lambda c: (1, "", ""), dest_root=str(tmp_path))
    assert out[0]["ok"] is False and out[0]["error"]


@pytest.mark.parametrize("bad", ["../etc/passwd", "a/b/c", "noslash", "-x/y", "a/--upload-pack=evil", "", "a/b\n", "a/.", "a/..", "a/...", "../x", "a/b.git", "a/-b"])
def test_malformed_full_name_is_recorded_without_running_git(bad, tmp_path):
    calls = []
    out = clone_repos([{"full_name": bad, "tier": "shallow"}], lambda c: calls.append(c) or (0, "", ""), dest_root=str(tmp_path))
    assert calls == []
    assert out[0]["ok"] is False and out[0]["error"]


def test_unknown_tier_in_selection_is_recorded_without_running_git(tmp_path):
    calls = []
    out = clone_repos([{"full_name": "a/b", "tier": "medium"}], lambda c: calls.append(c) or (0, "", ""), dest_root=str(tmp_path))
    assert calls == []
    assert out[0]["ok"] is False and "tier" in out[0]["error"]


def test_runner_timeout_is_recorded_and_batch_continues(tmp_path):
    def runner(cmd):
        if cmd[-1].endswith("slow__repo"):
            raise subprocess.TimeoutExpired(cmd, clone.CLONE_TIMEOUT_SECONDS)
        return (0, "", "")

    out = clone_repos(
        [{"full_name": "slow/repo", "tier": "deep"}, {"full_name": "ok/repo", "tier": "shallow"}],
        runner,
        dest_root=str(tmp_path),
    )
    assert out[0]["ok"] is False and "timeout" in out[0]["error"].lower()
    assert out[1]["ok"] is True


def test_default_runner_disables_prompts_and_sets_timeout(monkeypatch):
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw)
        raise subprocess.TimeoutExpired(cmd, kw["timeout"])

    monkeypatch.setattr(subprocess, "run", fake_run)
    rc, _out, err = default_runner(["git", "clone", "x"])
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert seen["timeout"] == clone.CLONE_TIMEOUT_SECONDS
    assert rc != 0 and "timeout" in err.lower()


def test_default_runner_maps_oserror_to_failed_call(monkeypatch):
    def fake_run(cmd, **kw):
        raise OSError("too many open files")

    monkeypatch.setattr(subprocess, "run", fake_run)
    rc, _out, err = default_runner(["git"])
    assert rc != 0 and "too many open files" in err


@pytest.mark.parametrize("bad", ["a/b", None, 42, ["a/b"]])
def test_non_dict_selection_is_recorded_not_raised(bad, tmp_path):
    calls = []
    out = clone_repos([bad, {"full_name": "ok/repo", "tier": "shallow"}], lambda c: calls.append(c) or (0, "", ""), dest_root=str(tmp_path))
    assert out[0]["ok"] is False and out[0]["error"]
    assert out[1]["ok"] is True
    assert len(calls) == 1


def test_main_missing_selections_file_is_clean_error(tmp_path, capsys):
    missing = tmp_path / "nope.json"
    assert clone.main([str(missing), "--dest-root", str(tmp_path / "c")]) == 2
    err = capsys.readouterr().err
    assert str(missing) in err and "Traceback" not in err


def test_main_corrupt_selections_file_is_clean_error(tmp_path, capsys):
    sel = tmp_path / "selections.json"
    sel.write_text("{not json")
    assert clone.main([str(sel), "--dest-root", str(tmp_path / "c")]) == 2
    err = capsys.readouterr().err
    assert str(sel) in err and "Traceback" not in err


@pytest.mark.parametrize("content", ['{"full_name": "a/b", "tier": "shallow"}', "42", "null", '"a/b"'])
def test_main_rejects_non_list_selections(content, tmp_path, capsys):
    sel = tmp_path / "selections.json"
    sel.write_text(content)  # valid JSON, but not the expected list
    assert clone.main([str(sel), "--dest-root", str(tmp_path / "c")]) == 2
    err = capsys.readouterr().err
    assert "must be a JSON list" in err and "Traceback" not in err


@pytest.mark.parametrize("name", ["org/.github", "org/.dotfiles", "a/b.c", "a/_b", "A-1/Re_po.js"])
def test_leading_dot_and_ordinary_names_are_accepted(name, tmp_path):
    calls = []
    out = clone_repos([{"full_name": name, "tier": "shallow"}], lambda c: calls.append(c) or (0, "", ""), dest_root=str(tmp_path))
    assert out[0]["ok"] is True and len(calls) == 1
    assert out[0]["path"] == os.path.join(str(tmp_path), name.replace("/", "__"))

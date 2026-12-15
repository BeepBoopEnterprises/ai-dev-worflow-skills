"""Shared external-process runner factory for search.py (gh) and clone.py (git).

A runner takes an argv and returns (returncode, stdout, stderr). A missing
binary, a hang past the timeout, or any other spawn error becomes a recorded
failed call (rc 127 / 124 / 126) instead of an exception, so one bad call never
aborts a batch.
"""
from __future__ import annotations

import os
import subprocess
from typing import Callable

Runner = Callable[[list[str]], tuple[int, str, str]]


def make_runner(
    label: str,
    timeout: int,
    *,
    env: dict[str, str] | None = None,
    not_found: str | None = None,
) -> Runner:
    """Build a runner for the tool `label`, bounded by `timeout` seconds.

    `env` entries are merged over os.environ at call time (for example
    GIT_TERMINAL_PROMPT=0). `not_found` overrides the missing-binary message.
    """
    missing = not_found or f"{label} not found on PATH"

    def runner(cmd: list[str]) -> tuple[int, str, str]:
        kwargs: dict = {"capture_output": True, "text": True, "check": False, "timeout": timeout}
        if env is not None:
            kwargs["env"] = {**os.environ, **env}
        try:
            proc = subprocess.run(cmd, **kwargs)
        except FileNotFoundError:
            return (127, "", missing)
        except subprocess.TimeoutExpired:
            return (124, "", f"{label} timed out after {timeout}s (timeout)")
        except OSError as exc:
            return (126, "", f"{label} could not run: {exc}")
        return (proc.returncode, proc.stdout, proc.stderr)

    return runner

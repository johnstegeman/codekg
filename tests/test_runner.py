from __future__ import annotations

import subprocess
from pathlib import Path

from codekg.vcs.command_runner import run_command


def test_run_command_delegates_to_subprocess(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def fake_run(*args, **kwargs) -> subprocess.CompletedProcess[str]:
        captured["args"] = args
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(args=["echo", "ok"], returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr("codekg.vcs.command_runner.subprocess.run", fake_run)

    result = run_command(["echo", "ok"], cwd=tmp_path, text=True)

    assert result.stdout == "ok"
    assert captured["args"] == (["echo", "ok"],)
    assert captured["kwargs"] == {
        "cwd": tmp_path,
        "check": False,
        "capture_output": True,
        "text": True,
    }

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Protocol


class CommandResult(Protocol):
    args: list[str] | tuple[str, ...]
    returncode: int
    stdout: str | bytes
    stderr: str | bytes


class CommandRunner(Protocol):
    def __call__(
        self,
        args: list[str],
        *,
        cwd: Path | None = None,
        text: bool = True,
    ) -> CommandResult:
        ...


def run_command(
    args: list[str],
    *,
    cwd: Path | None = None,
    text: bool = True,
) -> CommandResult:
    return subprocess.run(
        args,
        cwd=cwd,
        check=False,
        capture_output=True,
        text=text,
    )

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from codekg.domain.vcs import ChangedFile, RevisionMeta, VcsBackend
from codekg.vcs.command_runner import CommandRunner, run_command


class VcsError(RuntimeError):
    pass


class VcsAdapter(ABC):
    backend: VcsBackend

    def __init__(self, runner: CommandRunner = run_command) -> None:
        self.runner = runner

    @abstractmethod
    def list_revisions(
        self,
        repo_path: Path,
        *,
        limit: int,
        revision: str | None = None,
        from_revision: str | None = None,
        to_revision: str | None = None,
    ) -> list[RevisionMeta]:
        raise NotImplementedError

    @abstractmethod
    def get_changed_files(self, repo_path: Path, revision: str) -> list[ChangedFile]:
        raise NotImplementedError

    @abstractmethod
    def list_files(self, repo_path: Path, revision: str) -> list[str]:
        raise NotImplementedError

    @abstractmethod
    def read_file(self, repo_path: Path, revision: str, path: str) -> bytes:
        raise NotImplementedError

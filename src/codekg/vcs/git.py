from __future__ import annotations

from pathlib import Path

from codekg.domain.vcs import ChangedFile, ChangedFileStatus, RevisionMeta, VcsBackend
from codekg.vcs.base import VcsAdapter, VcsError


FIELD_SEP = "\x1f"


class GitAdapter(VcsAdapter):
    backend = VcsBackend.GIT

    def list_revisions(
        self,
        repo_path: Path,
        *,
        limit: int,
        revision: str | None = None,
        from_revision: str | None = None,
        to_revision: str | None = None,
    ) -> list[RevisionMeta]:
        target = _git_revision_range(
            revision=revision,
            from_revision=from_revision,
            to_revision=to_revision,
        )
        result = self.runner(
            [
                "git",
                "-C",
                str(repo_path),
                "log",
                target,
                "--date=iso-strict",
                f"--max-count={limit}",
                f"--format=%H{FIELD_SEP}%P{FIELD_SEP}%an{FIELD_SEP}%ae{FIELD_SEP}%aI{FIELD_SEP}%s",
            ]
        )
        _require_success(result, self.backend)
        revisions: list[RevisionMeta] = []
        for line in _lines(result.stdout):
            revision_id, parents, author_name, author_email, timestamp, summary = (
                line.split(FIELD_SEP, maxsplit=5)
            )
            revisions.append(
                RevisionMeta(
                    revision_id=revision_id,
                    parents=tuple(filter(None, parents.split())),
                    author_name=author_name,
                    author_email=author_email,
                    timestamp=timestamp,
                    summary=summary,
                )
            )
        return revisions

    def get_changed_files(self, repo_path: Path, revision: str) -> list[ChangedFile]:
        result = self.runner(
            [
                "git",
                "-C",
                str(repo_path),
                "diff-tree",
                "--root",
                "--no-commit-id",
                "--name-status",
                "-r",
                revision,
            ]
        )
        _require_success(result, self.backend)
        changed_files: list[ChangedFile] = []
        for line in _lines(result.stdout):
            parts = line.split("\t")
            status_code = parts[0]
            if status_code.startswith("R") and len(parts) >= 3:
                changed_files.append(
                    ChangedFile(
                        path=parts[2],
                        old_path=parts[1],
                        status=ChangedFileStatus.RENAMED,
                    )
                )
                continue
            if status_code.startswith("C") and len(parts) >= 3:
                changed_files.append(
                    ChangedFile(
                        path=parts[2],
                        old_path=parts[1],
                        status=ChangedFileStatus.COPIED,
                    )
                )
                continue
            path = parts[1] if len(parts) > 1 else parts[0]
            changed_files.append(
                ChangedFile(path=path, status=_git_status_to_changed_file_status(status_code))
            )
        return changed_files

    def read_file(self, repo_path: Path, revision: str, path: str) -> bytes:
        result = self.runner(
            ["git", "-C", str(repo_path), "show", f"{revision}:{path}"],
            text=False,
        )
        _require_success(result, self.backend)
        stdout = result.stdout
        return stdout if isinstance(stdout, bytes) else stdout.encode()

    def list_files(self, repo_path: Path, revision: str) -> list[str]:
        result = self.runner(
            ["git", "-C", str(repo_path), "ls-tree", "-r", "--name-only", revision]
        )
        _require_success(result, self.backend)
        return _lines(result.stdout)


def _git_status_to_changed_file_status(status_code: str) -> ChangedFileStatus:
    if status_code.startswith("A"):
        return ChangedFileStatus.ADDED
    if status_code.startswith("M"):
        return ChangedFileStatus.MODIFIED
    if status_code.startswith("D"):
        return ChangedFileStatus.DELETED
    return ChangedFileStatus.UNKNOWN


def _git_revision_range(
    *,
    revision: str | None,
    from_revision: str | None,
    to_revision: str | None,
) -> str:
    if revision is not None:
        return revision
    if from_revision and to_revision:
        return f"{from_revision}..{to_revision}"
    if from_revision:
        return f"{from_revision}..HEAD"
    if to_revision:
        return to_revision
    return "HEAD"


def _lines(stdout: str | bytes) -> list[str]:
    content = stdout.decode() if isinstance(stdout, bytes) else stdout
    return [line for line in content.splitlines() if line]


def _require_success(result: object, backend: VcsBackend) -> None:
    returncode = getattr(result, "returncode")
    if returncode == 0:
        return
    stderr = getattr(result, "stderr")
    message = stderr.decode() if isinstance(stderr, bytes) else stderr
    raise VcsError(f"{backend} command failed: {message.strip()}")

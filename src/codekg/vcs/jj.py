from __future__ import annotations

from pathlib import Path

from codekg.domain.vcs import ChangedFile, ChangedFileStatus, RevisionMeta, VcsBackend
from codekg.vcs.base import VcsAdapter, VcsError


FIELD_SEP = "\x1f"


class JjAdapter(VcsAdapter):
    backend = VcsBackend.JJ

    def list_revisions(
        self,
        repo_path: Path,
        *,
        limit: int,
        revision: str | None = None,
        from_revision: str | None = None,
        to_revision: str | None = None,
    ) -> list[RevisionMeta]:
        normalized_repo_path = repo_path.resolve()
        revset = _jj_revision_range(
            revision=revision,
            from_revision=from_revision,
            to_revision=to_revision,
        )
        template = (
            f"change_id ++ \"{FIELD_SEP}\" ++ commit_id ++ \"{FIELD_SEP}\" ++ "
            f"description.first_line() ++ \"{FIELD_SEP}\" ++ author.name() ++ "
            f"\"{FIELD_SEP}\" ++ author.email() ++ \"{FIELD_SEP}\" ++ "
            f"author.timestamp().local().format(\"%Y-%m-%dT%H:%M:%S%:z\") ++ "
            f"\"{FIELD_SEP}\" ++ parents.map(|c| c.commit_id()).join(\" \") ++ \"\\n\""
        )
        result = self.runner(
            [
                "jj",
                "--repository",
                str(normalized_repo_path),
                "--ignore-working-copy",
                "log",
                "--no-graph",
                "--revision",
                revset,
                "--limit",
                str(limit),
                "--template",
                template,
            ],
            cwd=normalized_repo_path,
        )
        _require_success(result, self.backend)
        revisions: list[RevisionMeta] = []
        for line in _lines(result.stdout):
            (
                change_id,
                revision_id,
                summary,
                author_name,
                author_email,
                timestamp,
                parents,
            ) = line.split(FIELD_SEP, maxsplit=6)
            revisions.append(
                RevisionMeta(
                    revision_id=revision_id,
                    parents=tuple(filter(None, parents.split())),
                    author_name=author_name,
                    author_email=author_email,
                    timestamp=timestamp,
                    summary=summary,
                    change_id=change_id,
                )
            )
        return revisions

    def get_changed_files(self, repo_path: Path, revision: str) -> list[ChangedFile]:
        normalized_repo_path = repo_path.resolve()
        result = self.runner(
            [
                "jj",
                "--repository",
                str(normalized_repo_path),
                "--ignore-working-copy",
                "diff",
                "--revision",
                revision,
                "--summary",
            ],
            cwd=normalized_repo_path,
        )
        _require_success(result, self.backend)
        changed_files: list[ChangedFile] = []
        for line in _lines(result.stdout):
            status_code, path = line.split(" ", maxsplit=1)
            changed_files.append(
                ChangedFile(
                    path=_normalize_repo_relative_path(normalized_repo_path, path),
                    status=_jj_status_to_changed_file_status(status_code),
                )
            )
        return changed_files

    def read_file(self, repo_path: Path, revision: str, path: str) -> bytes:
        normalized_repo_path = repo_path.resolve()
        result = self.runner(
            [
                "jj",
                "--repository",
                str(normalized_repo_path),
                "--ignore-working-copy",
                "file",
                "show",
                "--revision",
                revision,
                f"root:{path}",
            ],
            cwd=normalized_repo_path,
            text=False,
        )
        _require_success(result, self.backend)
        stdout = result.stdout
        return stdout if isinstance(stdout, bytes) else stdout.encode()

    def list_files(self, repo_path: Path, revision: str) -> list[str]:
        normalized_repo_path = repo_path.resolve()
        result = self.runner(
            [
                "jj",
                "--repository",
                str(normalized_repo_path),
                "--ignore-working-copy",
                "file",
                "list",
                "--revision",
                revision,
            ],
            cwd=normalized_repo_path,
        )
        _require_success(result, self.backend)
        return [
            _normalize_repo_relative_path(normalized_repo_path, path)
            for path in _lines(result.stdout)
        ]


def _jj_status_to_changed_file_status(status_code: str) -> ChangedFileStatus:
    if status_code == "A":
        return ChangedFileStatus.ADDED
    if status_code == "M":
        return ChangedFileStatus.MODIFIED
    if status_code == "D":
        return ChangedFileStatus.DELETED
    return ChangedFileStatus.UNKNOWN


def _jj_revision_range(
    *,
    revision: str | None,
    from_revision: str | None,
    to_revision: str | None,
) -> str:
    if revision is not None:
        return revision
    if from_revision and to_revision:
        return f"{from_revision}::{to_revision}"
    if from_revision:
        return f"{from_revision}::@"
    if to_revision:
        return f"::{to_revision}"
    return "::@"


def _lines(stdout: str | bytes) -> list[str]:
    content = stdout.decode() if isinstance(stdout, bytes) else stdout
    return [line for line in content.splitlines() if line]


def _normalize_repo_relative_path(repo_path: Path, path: str) -> str:
    path_value = Path(path)
    repo_prefixes = {
        repo_path.as_posix().rstrip("/"),
        repo_path.resolve(strict=False).as_posix().rstrip("/"),
    }
    for prefix in sorted(repo_prefixes, key=len, reverse=True):
        if prefix and path == prefix:
            return "."
        trimmed_prefix = f"{prefix}/"
        if prefix and path.startswith(trimmed_prefix):
            return path.removeprefix(trimmed_prefix)
    if path_value.is_absolute():
        normalized_path = path_value.resolve(strict=False)
        try:
            return normalized_path.relative_to(repo_path).as_posix()
        except ValueError:
            return normalized_path.as_posix()
    try:
        return path_value.resolve(strict=False).relative_to(repo_path).as_posix()
    except ValueError:
        return path_value.as_posix()


def _require_success(result: object, backend: VcsBackend) -> None:
    returncode = getattr(result, "returncode")
    if returncode == 0:
        return
    stderr = getattr(result, "stderr")
    message = stderr.decode() if isinstance(stderr, bytes) else stderr
    raise VcsError(f"{backend} command failed: {message.strip()}")

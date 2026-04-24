from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class VcsBackend(StrEnum):
    AUTO = "auto"
    GIT = "git"
    JJ = "jj"


class ChangedFileStatus(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"
    COPIED = "copied"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class RevisionMeta:
    revision_id: str
    parents: tuple[str, ...]
    author_name: str
    author_email: str
    timestamp: str
    summary: str
    change_id: str | None = None


@dataclass(frozen=True)
class ChangedFile:
    path: str
    status: ChangedFileStatus
    old_path: str | None = None

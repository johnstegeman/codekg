from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from codekg.domain.language import ParseableLanguage
from codekg.domain.semantic import SemanticRecord
from codekg.domain.structure import ParsedFileRecord, SymbolDeltaRecord
from codekg.domain.vcs import ChangedFileStatus, RevisionMeta, VcsBackend


class FileKind(StrEnum):
    SOURCE = "source"
    CONFIG = "config"
    OTHER = "other"


class SnapshotScope(StrEnum):
    TOUCHED = "touched"
    FULL = "full"


@dataclass(frozen=True)
class RepositoryRecord:
    id: str
    path: str
    backend: VcsBackend


@dataclass(frozen=True)
class FileTouchRecord:
    path: str
    status: ChangedFileStatus
    kind: FileKind
    language: ParseableLanguage | None = None
    old_path: str | None = None
    parsed_file: ParsedFileRecord | None = None


@dataclass(frozen=True)
class SnapshotFileRecord:
    path: str
    kind: FileKind
    language: ParseableLanguage | None = None
    parsed_file: ParsedFileRecord | None = None


@dataclass(frozen=True)
class IngestHistoryRecord:
    repository: RepositoryRecord
    revision: RevisionMeta
    touched_files: tuple[FileTouchRecord, ...]
    snapshot_files: tuple[SnapshotFileRecord, ...] = ()
    symbol_deltas: tuple[SymbolDeltaRecord, ...] = ()
    semantic: SemanticRecord | None = None

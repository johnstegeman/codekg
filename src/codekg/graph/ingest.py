from __future__ import annotations

from pathlib import Path
from typing import Protocol

from codekg.config import Settings
from codekg.domain.graph import (
    FileTouchRecord,
    IngestHistoryRecord,
    RepositoryRecord,
    SnapshotScope,
    SnapshotFileRecord,
)
from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import ParsedFileRecord
from codekg.domain.vcs import ChangedFile, ChangedFileStatus, VcsBackend
from codekg.graph.diff import diff_parsed_files
from codekg.graph.neo4j_writer import Neo4jGraphWriter, repository_id_for_path
from codekg.parsers import classify_file
from codekg.parsers.factory import build_parser
from codekg.semantic import extract_semantics
from codekg.vcs import build_vcs_adapter, detect_backend


class ReadFileCapable(Protocol):
    def list_files(self, repo_path: Path, revision: str) -> list[str]:
        ...

    def read_file(self, repo_path: Path, revision: str, path: str) -> bytes:
        ...


def build_ingest_history_records(
    repo: Path,
    *,
    vcs: VcsBackend,
    limit: int,
    revision: str | None = None,
    from_revision: str | None = None,
    to_revision: str | None = None,
    snapshot_scope: SnapshotScope = SnapshotScope.TOUCHED,
) -> tuple[RepositoryRecord, list[IngestHistoryRecord]]:
    backend = detect_backend(repo) if vcs == VcsBackend.AUTO else vcs
    adapter = build_vcs_adapter(repo, backend)
    repository = RepositoryRecord(
        id=repository_id_for_path(repo),
        path=str(repo.resolve()),
        backend=backend,
    )
    revisions = adapter.list_revisions(
        repo,
        limit=limit,
        revision=revision,
        from_revision=from_revision,
        to_revision=to_revision,
    )
    records: list[IngestHistoryRecord] = []
    for item in revisions:
        changed_files = adapter.get_changed_files(repo, item.revision_id)
        snapshot_files = _build_snapshot_files(
            adapter=adapter,
            repo=repo,
            revision_id=item.revision_id,
            changed_files=tuple(changed_files),
            snapshot_scope=snapshot_scope,
        )
        snapshot_files_by_path = {snapshot_file.path: snapshot_file for snapshot_file in snapshot_files}
        touched_files = tuple(
            _build_file_touch_record(
                path=changed_file.path,
                status=changed_file.status,
                old_path=changed_file.old_path,
                snapshot_file=snapshot_files_by_path.get(changed_file.path),
            )
            for changed_file in changed_files
        )
        symbol_deltas = tuple(
            delta
            for file_touch in touched_files
            for delta in _build_symbol_deltas(
                adapter=adapter,
                repo=repo,
                revision=item.revision_id,
                parents=item.parents,
                file_touch=file_touch,
            )
        )
        records.append(
            IngestHistoryRecord(
                repository=repository,
                revision=item,
                touched_files=touched_files,
                snapshot_files=snapshot_files,
                symbol_deltas=symbol_deltas,
                semantic=extract_semantics(item.summary, touched_files),
            )
        )
    return repository, records


def ingest_history(
    settings: Settings,
    repo: Path,
    *,
    vcs: VcsBackend,
    limit: int,
    revision: str | None = None,
    from_revision: str | None = None,
    to_revision: str | None = None,
    snapshot_scope: SnapshotScope = SnapshotScope.TOUCHED,
) -> tuple[RepositoryRecord, list[IngestHistoryRecord]]:
    repository, records = build_ingest_history_records(
        repo,
        vcs=vcs,
        limit=limit,
        revision=revision,
        from_revision=from_revision,
        to_revision=to_revision,
        snapshot_scope=snapshot_scope,
    )
    writer = Neo4jGraphWriter(settings)
    writer.write_history(repository, records)
    return repository, records


def _build_file_touch_record(
    *,
    path: str,
    status: ChangedFileStatus,
    old_path: str | None,
    snapshot_file: SnapshotFileRecord | None,
) -> FileTouchRecord:
    kind, language = classify_file(Path(path))
    return FileTouchRecord(
        path=path,
        status=status,
        kind=kind,
        language=language,
        old_path=old_path,
        parsed_file=snapshot_file.parsed_file if snapshot_file is not None else None,
    )


def _build_snapshot_files(
    *,
    adapter: ReadFileCapable,
    repo: Path,
    revision_id: str,
    changed_files: tuple[ChangedFile, ...],
    snapshot_scope: SnapshotScope,
) -> tuple[SnapshotFileRecord, ...]:
    paths = (
        tuple(
            changed_file.path
            for changed_file in changed_files
            if changed_file.status != ChangedFileStatus.DELETED
        )
        if snapshot_scope == SnapshotScope.TOUCHED
        else tuple(adapter.list_files(repo, revision_id))
    )
    return tuple(
        _build_snapshot_file_record(
            adapter=adapter,
            repo=repo,
            revision_id=revision_id,
            path=path,
        )
        for path in dict.fromkeys(paths)
    )


def _build_snapshot_file_record(
    *,
    adapter: ReadFileCapable,
    repo: Path,
    revision_id: str,
    path: str,
) -> SnapshotFileRecord:
    kind, language = classify_file(Path(path))
    parsed_file = _parse_file_if_supported(
        adapter=adapter,
        repo=repo,
        revision_id=revision_id,
        path=path,
        status=ChangedFileStatus.MODIFIED,
        kind=kind,
        language=language,
    )
    return SnapshotFileRecord(
        path=path,
        kind=kind,
        language=language,
        parsed_file=parsed_file,
    )


def _parse_file_if_supported(
    *,
    adapter: object,
    repo: Path,
    revision_id: str,
    path: str,
    status: ChangedFileStatus,
    kind: object,
    language: ParseableLanguage | None,
) -> ParsedFileRecord | None:
    if status == ChangedFileStatus.DELETED:
        return None
    if language is None:
        return None
    parser = build_parser(language)
    if parser is None:
        return None
    contents = adapter.read_file(repo, revision_id, path)
    return parser.parse(path, contents.decode("utf-8"))


def _build_symbol_deltas(
    *,
    adapter: ReadFileCapable,
    repo: Path,
    revision: str,
    parents: tuple[str, ...],
    file_touch: FileTouchRecord,
) -> tuple:
    if file_touch.language is None:
        return ()
    current = file_touch.parsed_file
    previous = None
    if parents:
        previous = _parse_file_at_revision(
            adapter=adapter,
            repo=repo,
            revision_id=parents[0],
            path=file_touch.old_path or file_touch.path,
            language=file_touch.language,
        )
    return diff_parsed_files(current, previous)


def _parse_file_at_revision(
    *,
    adapter: ReadFileCapable,
    repo: Path,
    revision_id: str,
    path: str,
    language: ParseableLanguage,
) -> ParsedFileRecord | None:
    parser = build_parser(language)
    if parser is None:
        return None
    try:
        contents = adapter.read_file(repo, revision_id, path)
    except Exception:
        return None
    return parser.parse(path, contents.decode("utf-8"))

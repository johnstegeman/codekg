from __future__ import annotations

from pathlib import Path

from neo4j.exceptions import TransientError

from codekg.config import Settings
from codekg.domain.graph import (
    FileKind,
    FileTouchRecord,
    IngestHistoryRecord,
    RepositoryRecord,
    SnapshotScope,
    SnapshotFileRecord,
)
from codekg.domain.language import ParseableLanguage
from codekg.domain.semantic import SemanticRecord
from codekg.domain.structure import (
    ImportRecord,
    ParsedFileRecord,
    SymbolDeltaKind,
    SymbolDeltaRecord,
    SymbolKind,
    SymbolRecord,
)
from codekg.domain.vcs import ChangedFileStatus, ChangedFile, RevisionMeta, VcsBackend
from codekg.graph.diff import diff_parsed_files
from codekg.graph.ingest import build_ingest_history_records, ingest_history
from codekg.graph.neo4j_writer import (
    Neo4jGraphWriter,
    change_intent_node_id,
    feature_node_id,
    imported_module_node_id,
    repository_id_for_path,
    revision_node_id,
    subsystem_node_id,
    symbol_node_id,
)


def test_repository_id_for_path(tmp_path: Path) -> None:
    repository_id = repository_id_for_path(tmp_path)

    assert repository_id.startswith(f"{tmp_path.resolve().name}-")
    assert str(tmp_path.resolve()) not in repository_id


def test_revision_node_id_is_repository_scoped() -> None:
    assert revision_node_id("repo-a", "zzzzzzzz") != revision_node_id("repo-b", "zzzzzzzz")
    assert revision_node_id("repo-a", "zzzzzzzz") == "repo-a:rev:zzzzzzzz"


def test_other_graph_node_ids_are_repository_scoped() -> None:
    assert symbol_node_id("repo-a", "symbol") != symbol_node_id("repo-b", "symbol")
    assert imported_module_node_id("repo-a", "readme.md") != imported_module_node_id(
        "repo-b", "readme.md"
    )
    assert change_intent_node_id("repo-a", "docs-only") != change_intent_node_id(
        "repo-b", "docs-only"
    )
    assert feature_node_id("repo-a", "update readme") != feature_node_id(
        "repo-b", "update readme"
    )
    assert subsystem_node_id("repo-a", "readme.md") != subsystem_node_id(
        "repo-b", "readme.md"
    )


def test_build_ingest_history_records(monkeypatch, tmp_path: Path) -> None:
    revision = RevisionMeta(
        revision_id="rev-1",
        parents=("parent-1",),
        author_name="Alice",
        author_email="alice@example.com",
        timestamp="2026-04-24T12:00:00Z",
        summary="Add parser",
        change_id="change-1",
    )

    class FakeAdapter:
        def list_revisions(
            self,
            repo_path: Path,
            *,
            limit: int,
            revision: str | None = None,
            from_revision: str | None = None,
            to_revision: str | None = None,
        ):
            assert repo_path == tmp_path
            assert limit == 5
            assert revision is None
            assert from_revision is None
            assert to_revision is None
            return [revision_record]

        def get_changed_files(self, repo_path: Path, revision_id: str):
            assert repo_path == tmp_path
            assert revision_id == "rev-1"
            return [
                ChangedFile(path="src/app.py", status=ChangedFileStatus.ADDED),
                ChangedFile(
                    path=".env",
                    old_path=None,
                    status=ChangedFileStatus.MODIFIED,
                ),
            ]

        def read_file(self, repo_path: Path, revision_id: str, path: str) -> bytes:
            assert path == "src/app.py"
            if revision_id == "parent-1":
                raise FileNotFoundError(path)
            return b"def run():\n    return 1\n"

        def list_files(self, repo_path: Path, revision: str) -> list[str]:
            return ["src/app.py", ".env"]

    monkeypatch.setattr("codekg.graph.ingest.detect_backend", lambda repo: VcsBackend.JJ)
    monkeypatch.setattr("codekg.graph.ingest.build_vcs_adapter", lambda repo, backend: FakeAdapter())

    revision_record = revision

    repository, records = build_ingest_history_records(
        tmp_path,
        vcs=VcsBackend.AUTO,
        limit=5,
    )

    assert repository == RepositoryRecord(
        id=repository_id_for_path(tmp_path),
        path=str(tmp_path.resolve()),
        backend=VcsBackend.JJ,
    )
    assert len(records) == 1
    record = records[0]
    assert record.repository == repository
    assert record.revision == revision
    assert len(record.touched_files) == 2
    assert len(record.snapshot_files) == 2
    assert [item.path for item in record.snapshot_files] == ["src/app.py", ".env"]
    assert record.snapshot_files[0].parsed_file is not None
    assert record.snapshot_files[1].kind == FileKind.CONFIG
    python_file = record.touched_files[0]
    assert python_file.path == "src/app.py"
    assert python_file.kind == FileKind.SOURCE
    assert python_file.language == ParseableLanguage.PYTHON
    assert python_file.parsed_file is not None
    assert [symbol.qualified_name for symbol in python_file.parsed_file.symbols] == [
        "src.app",
        "src.app.run",
    ]
    assert all(symbol.fingerprint for symbol in python_file.parsed_file.symbols)
    config_file = record.touched_files[1]
    assert config_file.path == ".env"
    assert config_file.kind == FileKind.CONFIG
    assert config_file.parsed_file is None
    assert {(delta.symbol.qualified_name, delta.kind) for delta in record.symbol_deltas} == {
        ("src.app", SymbolDeltaKind.ADDED),
        ("src.app.run", SymbolDeltaKind.ADDED),
    }


def test_build_ingest_history_records_supports_full_snapshot_scope(monkeypatch, tmp_path: Path) -> None:
    revision = RevisionMeta(
        revision_id="rev-1",
        parents=(),
        author_name="Alice",
        author_email="alice@example.com",
        timestamp="2026-04-24T12:00:00Z",
        summary="Add parser",
        change_id="change-1",
    )

    class FakeAdapter:
        def list_revisions(self, repo_path: Path, *, limit: int, revision=None, from_revision=None, to_revision=None):
            return [revision_record]

        def get_changed_files(self, repo_path: Path, revision_id: str):
            return [ChangedFile(path="src/app.swift", status=ChangedFileStatus.MODIFIED)]

        def read_file(self, repo_path: Path, revision_id: str, path: str) -> bytes:
            if path == "src/app.swift":
                return b"import Foundation\n"
            return b"key=value\n"

        def list_files(self, repo_path: Path, revision: str) -> list[str]:
            return ["src/app.swift", ".env"]

    monkeypatch.setattr("codekg.graph.ingest.detect_backend", lambda repo: VcsBackend.JJ)
    monkeypatch.setattr("codekg.graph.ingest.build_vcs_adapter", lambda repo, backend: FakeAdapter())

    revision_record = revision

    _, records = build_ingest_history_records(
        tmp_path,
        vcs=VcsBackend.AUTO,
        limit=5,
        snapshot_scope=SnapshotScope.FULL,
    )

    assert [item.path for item in records[0].snapshot_files] == ["src/app.swift", ".env"]


def test_build_ingest_history_records_skips_deleted_files_in_touched_snapshots(
    monkeypatch, tmp_path: Path
) -> None:
    revision = RevisionMeta(
        revision_id="rev-1",
        parents=("parent-1",),
        author_name="Alice",
        author_email="alice@example.com",
        timestamp="2026-04-24T12:00:00Z",
        summary="Remove parser",
        change_id="change-1",
    )

    class FakeAdapter:
        def list_revisions(self, repo_path: Path, *, limit: int, revision=None, from_revision=None, to_revision=None):
            return [revision_record]

        def get_changed_files(self, repo_path: Path, revision_id: str):
            return [ChangedFile(path="src/deleted.rs", status=ChangedFileStatus.DELETED)]

        def read_file(self, repo_path: Path, revision_id: str, path: str) -> bytes:
            assert revision_id == "parent-1"
            assert path == "src/deleted.rs"
            return b"pub fn old() {}\n"

        def list_files(self, repo_path: Path, revision: str) -> list[str]:
            return []

    monkeypatch.setattr("codekg.graph.ingest.detect_backend", lambda repo: VcsBackend.JJ)
    monkeypatch.setattr("codekg.graph.ingest.build_vcs_adapter", lambda repo, backend: FakeAdapter())

    revision_record = revision

    _, records = build_ingest_history_records(
        tmp_path,
        vcs=VcsBackend.AUTO,
        limit=5,
    )

    assert records[0].snapshot_files == ()
    assert records[0].touched_files[0].parsed_file is None
    assert {delta.kind for delta in records[0].symbol_deltas} == {SymbolDeltaKind.REMOVED}


def test_ingest_history_writes_records(monkeypatch, tmp_path: Path) -> None:
    repository = RepositoryRecord(
        id="repo-id",
        path=str(tmp_path),
        backend=VcsBackend.GIT,
    )
    records = [
        IngestHistoryRecord(
            repository=repository,
            revision=RevisionMeta(
                revision_id="rev-1",
                parents=(),
                author_name="Alice",
                author_email="alice@example.com",
                timestamp="2026-04-24T12:00:00Z",
                summary="Add parser",
            ),
            touched_files=(),
            snapshot_files=(),
        )
    ]
    captured: dict[str, object] = {}

    class FakeWriter:
        def __init__(self, settings: Settings) -> None:
            captured["settings"] = settings

        def write_history(
            self,
            repository_arg: RepositoryRecord,
            records_arg: list[IngestHistoryRecord],
        ) -> None:
            captured["repository"] = repository_arg
            captured["records"] = records_arg

    monkeypatch.setattr(
        "codekg.graph.ingest.build_ingest_history_records",
        lambda repo, *, vcs, limit, revision=None, from_revision=None, to_revision=None, snapshot_scope=None: (
            repository,
            records,
        ),
    )
    monkeypatch.setattr("codekg.graph.ingest.Neo4jGraphWriter", FakeWriter)

    settings = Settings(
        neo4j_uri="bolt://localhost:7687",
        neo4j_username="neo4j",
        neo4j_password="secret",
    )
    result_repository, result_records = ingest_history(
        settings,
        tmp_path,
        vcs=VcsBackend.GIT,
        limit=1,
    )

    assert captured["settings"] == settings
    assert captured["repository"] == repository
    assert captured["records"] == records
    assert result_repository == repository
    assert result_records == records


def test_neo4j_graph_writer_writes_repository_revision_and_files(monkeypatch) -> None:
    class FakeResult:
        def consume(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, object]]] = []

        def __enter__(self) -> "FakeSession":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def run(self, statement: str, parameters: dict[str, object]) -> FakeResult:
            self.calls.append((statement, parameters))
            return FakeResult()

    class FakeDriver:
        def __init__(self) -> None:
            self.database: str | None = None
            self.session_instance = FakeSession()

        def __enter__(self) -> "FakeDriver":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def session(self, *, database: str) -> FakeSession:
            self.database = database
            return self.session_instance

    fake_driver = FakeDriver()

    monkeypatch.setattr(
        "codekg.graph.neo4j_writer.GraphDatabase.driver",
        lambda uri, auth: fake_driver,
    )

    writer = Neo4jGraphWriter(
        Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        )
    )
    repository = RepositoryRecord(
        id="repo-id",
        path="/tmp/repo",
        backend=VcsBackend.JJ,
    )
    records = [
        IngestHistoryRecord(
            repository=repository,
            revision=RevisionMeta(
                revision_id="rev-1",
                parents=("parent-1",),
                author_name="Alice",
                author_email="alice@example.com",
                timestamp="2026-04-24T12:00:00Z",
                summary="Add parser",
                change_id="change-1",
            ),
            touched_files=(
                FileTouchRecord(
                    path="src/app.py",
                    status=ChangedFileStatus.ADDED,
                    kind=FileKind.SOURCE,
                    language=ParseableLanguage.PYTHON,
                    old_path=None,
                    parsed_file=ParsedFileRecord(
                        path="src/app.py",
                        language=ParseableLanguage.PYTHON,
                        symbols=(
                            SymbolRecord(
                                id="python:src/app.py:module:src.app",
                                path="src/app.py",
                                language=ParseableLanguage.PYTHON,
                                kind=SymbolKind.MODULE,
                                name="app",
                                qualified_name="src.app",
                                fingerprint="module-fp",
                                start_line=1,
                                end_line=3,
                            ),
                        ),
                        imports=(),
                    ),
                ),
            ),
            snapshot_files=(
                SnapshotFileRecord(
                    path="src/app.py",
                    kind=FileKind.SOURCE,
                    language=ParseableLanguage.PYTHON,
                    parsed_file=ParsedFileRecord(
                        path="src/app.py",
                        language=ParseableLanguage.PYTHON,
                        symbols=(
                            SymbolRecord(
                                id="python:src/app.py:module:src.app",
                                path="src/app.py",
                                language=ParseableLanguage.PYTHON,
                                kind=SymbolKind.MODULE,
                                name="app",
                                qualified_name="src.app",
                                fingerprint="module-fp",
                                start_line=1,
                                end_line=3,
                            ),
                        ),
                            imports=(
                                ImportRecord(
                                    importer_path="src/app.py",
                                    imported_module="typing",
                                    language=ParseableLanguage.PYTHON,
                                ),
                            ),
                    ),
                ),
                SnapshotFileRecord(
                    path=".env",
                    kind=FileKind.CONFIG,
                    language=None,
                    parsed_file=None,
                ),
            ),
            symbol_deltas=(
                SymbolDeltaRecord(
                    symbol=SymbolRecord(
                        id="python:src/app.py:module:src.app",
                        path="src/app.py",
                        language=ParseableLanguage.PYTHON,
                        kind=SymbolKind.MODULE,
                        name="app",
                        qualified_name="src.app",
                        fingerprint="module-fp",
                        start_line=1,
                        end_line=3,
                    ),
                    kind=SymbolDeltaKind.ADDED,
                ),
            ),
            semantic=SemanticRecord(
                change_intents=("feature",),
                features=("add parser",),
                subsystems=("src",),
            ),
        )
    ]

    writer.write_history(repository, records)

    assert fake_driver.database == "neo4j"
    assert len(fake_driver.session_instance.calls) == 11
    repository_call = fake_driver.session_instance.calls[0]
    assert repository_call[1] == {
        "id": "repo-id",
        "path": "/tmp/repo",
        "backend": "jj",
    }
    revision_call = fake_driver.session_instance.calls[1]
    assert revision_call[1] == {
        "repository_id": "repo-id",
        "revision_id": "repo-id:rev:rev-1",
        "vcs_revision_id": "rev-1",
        "summary": "Add parser",
        "timestamp": "2026-04-24T12:00:00Z",
        "author_name": "Alice",
        "author_email": "alice@example.com",
        "change_id": "change-1",
        "snapshot_id": "repo-id:snapshot:rev-1",
    }
    parent_call = fake_driver.session_instance.calls[2]
    assert parent_call[1] == {
        "rows": [
            {
                "repository_id": "repo-id",
                "parent_id": "repo-id:rev:parent-1",
                "parent_vcs_revision_id": "parent-1",
                "child_id": "repo-id:rev:rev-1",
            }
        ]
    }
    touch_call = fake_driver.session_instance.calls[3]
    assert touch_call[1] == {
        "rows": [
            {
                "revision_id": "repo-id:rev:rev-1",
                "file_id": "repo-id:src/app.py",
                "path": "src/app.py",
                "kind": "source",
                "language": "python",
                "is_config": False,
                "status": "added",
                "old_path": None,
            }
        ]
    }
    snapshot_call = fake_driver.session_instance.calls[4]
    assert snapshot_call[1] == {
        "rows": [
            {
                "snapshot_id": "repo-id:snapshot:rev-1",
                "file_id": "repo-id:src/app.py",
                "path": "src/app.py",
                "kind": "source",
                "language": "python",
                "is_config": False,
            },
            {
                "snapshot_id": "repo-id:snapshot:rev-1",
                "file_id": "repo-id:.env",
                "path": ".env",
                "kind": "config",
                "language": None,
                "is_config": True,
            },
        ]
    }
    parsed_symbol_call = fake_driver.session_instance.calls[5]
    assert "DECLARES" in parsed_symbol_call[0]
    assert parsed_symbol_call[1] == {
        "rows": [
            {
                "id": "repo-id:symbol:python:src/app.py:module:src.app",
                "repository_id": "repo-id",
                "source_symbol_id": "python:src/app.py:module:src.app",
                "path": "src/app.py",
                "language": "python",
                "kind": "module",
                "name": "app",
                "qualified_name": "src.app",
                "start_line": 1,
                "end_line": 3,
                "file_id": "repo-id:src/app.py",
            }
        ]
    }
    import_call = fake_driver.session_instance.calls[6]
    assert "ImportedModule" in import_call[0]
    assert import_call[1] == {
        "rows": [
            {
                "file_id": "repo-id:src/app.py",
                "module_id": "repo-id:imported-module:typing",
                "module_name": "typing",
                "repository_id": "repo-id",
                "language": "python",
                "imported_symbol": None,
                "is_from_import": False,
            }
        ]
    }
    delta_call = fake_driver.session_instance.calls[7]
    assert "UNWIND $rows AS row" in delta_call[0]
    assert delta_call[1] == {
        "rows": [
            {
                "revision_id": "repo-id:rev:rev-1",
                "symbol_id": "repo-id:symbol:python:src/app.py:module:src.app",
                "repository_id": "repo-id",
                "source_symbol_id": "python:src/app.py:module:src.app",
                "path": "src/app.py",
                "language": "python",
                "kind": "module",
                "name": "app",
                "qualified_name": "src.app",
                "start_line": 1,
                "end_line": 3,
            }
        ]
    }
    assert "ADDS_SYMBOL" in delta_call[0]
    semantic_intent_call = fake_driver.session_instance.calls[8]
    assert "ChangeIntent" in semantic_intent_call[0]
    assert semantic_intent_call[1] == {
        "rows": [
            {
                "revision_id": "repo-id:rev:rev-1",
                "repository_id": "repo-id",
                "intent_id": "repo-id:change-intent:feature",
                "name": "feature",
            }
        ]
    }
    semantic_feature_call = fake_driver.session_instance.calls[9]
    assert "Feature" in semantic_feature_call[0]
    assert semantic_feature_call[1] == {
        "rows": [
            {
                "revision_id": "repo-id:rev:rev-1",
                "repository_id": "repo-id",
                "feature_id": "repo-id:feature:add parser",
                "name": "add parser",
            }
        ]
    }
    semantic_subsystem_call = fake_driver.session_instance.calls[10]
    assert "Subsystem" in semantic_subsystem_call[0]
    assert semantic_subsystem_call[1] == {
        "rows": [
            {
                "revision_id": "repo-id:rev:rev-1",
                "repository_id": "repo-id",
                "subsystem_id": "repo-id:subsystem:src",
                "name": "src",
            }
        ]
    }


def test_neo4j_graph_writer_retries_transient_errors(monkeypatch) -> None:
    repository = RepositoryRecord(
        id="repo-id",
        path="/tmp/repo",
        backend=VcsBackend.JJ,
    )
    record = IngestHistoryRecord(
        repository=repository,
        revision=RevisionMeta(
            revision_id="rev-1",
            parents=(),
            author_name="Alice",
            author_email="alice@example.com",
            timestamp="2026-04-24T12:00:00Z",
            summary="Add parser",
        ),
        touched_files=(),
        snapshot_files=(),
    )
    calls = {"count": 0}

    def fake_write_revision(session, repository_arg, record_arg):
        calls["count"] += 1
        assert repository_arg == repository
        assert record_arg == record
        if calls["count"] < 3:
            raise TransientError("Neo.TransientError.Transaction.DeadlockDetected")

    monkeypatch.setattr(Neo4jGraphWriter, "_write_revision", staticmethod(fake_write_revision))
    monkeypatch.setattr("codekg.graph.neo4j_writer.time.sleep", lambda _: None)

    Neo4jGraphWriter._write_revision_with_retry(
        object(),
        repository,
        record,
        max_attempts=4,
    )

    assert calls["count"] == 3


def test_diff_parsed_files_detects_added_removed_and_modified_symbols() -> None:
    previous = ParsedFileRecord(
        path="src/app.py",
        language=ParseableLanguage.PYTHON,
        symbols=(
            SymbolRecord(
                id="module",
                path="src/app.py",
                language=ParseableLanguage.PYTHON,
                kind=SymbolKind.MODULE,
                name="app",
                qualified_name="src.app",
                fingerprint="v1",
            ),
            SymbolRecord(
                id="old-function",
                path="src/app.py",
                language=ParseableLanguage.PYTHON,
                kind=SymbolKind.FUNCTION,
                name="old",
                qualified_name="src.app.old",
                fingerprint="old",
            ),
        ),
        imports=(),
    )
    current = ParsedFileRecord(
        path="src/app.py",
        language=ParseableLanguage.PYTHON,
        symbols=(
            SymbolRecord(
                id="module",
                path="src/app.py",
                language=ParseableLanguage.PYTHON,
                kind=SymbolKind.MODULE,
                name="app",
                qualified_name="src.app",
                fingerprint="v2",
            ),
            SymbolRecord(
                id="new-function",
                path="src/app.py",
                language=ParseableLanguage.PYTHON,
                kind=SymbolKind.FUNCTION,
                name="new",
                qualified_name="src.app.new",
                fingerprint="new",
            ),
        ),
        imports=(),
    )

    deltas = diff_parsed_files(current, previous)

    assert [(delta.symbol.id, delta.kind) for delta in deltas] == [
        ("new-function", SymbolDeltaKind.ADDED),
        ("old-function", SymbolDeltaKind.REMOVED),
        ("module", SymbolDeltaKind.MODIFIED),
    ]

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from neo4j import GraphDatabase
from neo4j.exceptions import TransientError

from codekg.config import Settings
from codekg.domain.graph import IngestHistoryRecord, RepositoryRecord, SnapshotFileRecord
from codekg.domain.structure import (
    ParsedFileRecord,
    SymbolDeltaKind,
    SymbolDeltaRecord,
)


def repository_id_for_path(repo: Path) -> str:
    resolved = str(repo.resolve())
    digest = hashlib.sha1(resolved.encode("utf-8")).hexdigest()[:12]
    return f"{repo.resolve().name}-{digest}"


def revision_node_id(repository_id: str, revision_id: str) -> str:
    return f"{repository_id}:rev:{revision_id}"


def symbol_node_id(repository_id: str, symbol_id: str) -> str:
    return f"{repository_id}:symbol:{symbol_id}"


def imported_module_node_id(repository_id: str, module_name: str) -> str:
    return f"{repository_id}:imported-module:{module_name}"


def change_intent_node_id(repository_id: str, name: str) -> str:
    return f"{repository_id}:change-intent:{name}"


def feature_node_id(repository_id: str, name: str) -> str:
    return f"{repository_id}:feature:{name}"


def subsystem_node_id(repository_id: str, name: str) -> str:
    return f"{repository_id}:subsystem:{name}"


class Neo4jGraphWriter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def write_history(
        self,
        repository: RepositoryRecord,
        records: list[IngestHistoryRecord],
    ) -> None:
        with GraphDatabase.driver(
            self.settings.neo4j_uri,
            auth=(
                self.settings.neo4j_username,
                self.settings.neo4j_password.get_secret_value(),
            ),
        ) as driver:
            with driver.session(database=self.settings.neo4j_database) as session:
                session.run(
                    """
                    MERGE (repo:Repository {id: $id})
                    SET repo.path = $path,
                        repo.vcs_backend = $backend
                    """,
                    {
                        "id": repository.id,
                        "path": repository.path,
                        "backend": repository.backend.value,
                    },
                ).consume()
                for record in records:
                    self._write_revision_with_retry(session, repository, record)

    @classmethod
    def _write_revision_with_retry(
        cls,
        session: object,
        repository: RepositoryRecord,
        record: IngestHistoryRecord,
        *,
        max_attempts: int = 4,
        retry_delay_seconds: float = 0.2,
    ) -> None:
        for attempt in range(1, max_attempts + 1):
            try:
                cls._write_revision(session, repository, record)
                return
            except TransientError:
                if attempt == max_attempts:
                    raise
                time.sleep(retry_delay_seconds * attempt)

    @staticmethod
    def _write_revision(
        session: object,
        repository: RepositoryRecord,
        record: IngestHistoryRecord,
    ) -> None:
        revision = record.revision
        revision_id = revision_node_id(repository.id, revision.revision_id)
        snapshot_id = f"{repository.id}:snapshot:{revision.revision_id}"

        session.run(
            """
            MATCH (repo:Repository {id: $repository_id})
            MERGE (rev:Revision {id: $revision_id})
            SET rev.repository_id = $repository_id,
                rev.vcs_revision_id = $vcs_revision_id,
                rev.summary = $summary,
                rev.timestamp = $timestamp,
                rev.author_name = $author_name,
                rev.author_email = $author_email,
                rev.change_id = $change_id
            MERGE (repo)-[:HAS_REVISION]->(rev)
            MERGE (snapshot:Snapshot {id: $snapshot_id})
            SET snapshot.repository_id = $repository_id,
                snapshot.revision_id = $vcs_revision_id
            MERGE (repo)-[:HAS_SNAPSHOT]->(snapshot)
            MERGE (snapshot)-[:FOR_REVISION]->(rev)
            """,
            {
                "repository_id": repository.id,
                "revision_id": revision_id,
                "vcs_revision_id": revision.revision_id,
                "summary": revision.summary,
                "timestamp": revision.timestamp,
                "author_name": revision.author_name,
                "author_email": revision.author_email,
                "change_id": revision.change_id,
                "snapshot_id": snapshot_id,
            },
        ).consume()

        if revision.parents:
            session.run(
                """
                UNWIND $rows AS row
                MERGE (parent:Revision {id: row.parent_id})
                ON CREATE SET parent.repository_id = row.repository_id,
                              parent.vcs_revision_id = row.parent_vcs_revision_id
                MERGE (child:Revision {id: row.child_id})
                MERGE (child)-[:PARENT]->(parent)
                """,
                {
                    "rows": [
                        {
                            "repository_id": repository.id,
                            "parent_id": revision_node_id(repository.id, parent_id),
                            "parent_vcs_revision_id": parent_id,
                            "child_id": revision_id,
                        }
                        for parent_id in revision.parents
                    ]
                },
            ).consume()

        if record.touched_files:
            session.run(
                """
                UNWIND $rows AS row
                MATCH (rev:Revision {id: row.revision_id})
                MERGE (file:File {id: row.file_id})
                SET file.path = row.path,
                    file.kind = row.kind,
                    file.parseable_language = row.language,
                    file.is_config = row.is_config
                MERGE (rev)-[touch:TOUCHES]->(file)
                SET touch.status = row.status,
                    touch.old_path = row.old_path
                """,
                {
                    "rows": [
                        {
                            "revision_id": revision_id,
                            "file_id": f"{repository.id}:{file_touch.path}",
                            "path": file_touch.path,
                            "kind": file_touch.kind.value,
                            "language": file_touch.language.value if file_touch.language else None,
                            "is_config": file_touch.kind.value == "config",
                            "status": file_touch.status.value,
                            "old_path": file_touch.old_path,
                        }
                        for file_touch in record.touched_files
                    ]
                },
            ).consume()

        if record.snapshot_files:
            Neo4jGraphWriter._write_snapshot_files(session, repository, snapshot_id, record.snapshot_files)

        if record.symbol_deltas:
            Neo4jGraphWriter._write_symbol_deltas(
                session,
                repository.id,
                revision_id,
                record.symbol_deltas,
            )
        if record.semantic is not None:
            Neo4jGraphWriter._write_semantics(
                session,
                repository.id,
                revision_id,
                record.semantic,
            )

    @staticmethod
    def _write_snapshot_files(
        session: object,
        repository: RepositoryRecord,
        snapshot_id: str,
        snapshot_files: tuple[SnapshotFileRecord, ...],
    ) -> None:
        session.run(
            """
            UNWIND $rows AS row
            MATCH (snapshot:Snapshot {id: row.snapshot_id})
            MERGE (file:File {id: row.file_id})
            SET file.path = row.path,
                file.kind = row.kind,
                file.parseable_language = row.language,
                file.is_config = row.is_config
            MERGE (snapshot)-[:CONTAINS_FILE]->(file)
            """,
            {
                "rows": [
                    {
                        "snapshot_id": snapshot_id,
                        "file_id": f"{repository.id}:{snapshot_file.path}",
                        "path": snapshot_file.path,
                        "kind": snapshot_file.kind.value,
                        "language": snapshot_file.language.value if snapshot_file.language else None,
                        "is_config": snapshot_file.kind.value == "config",
                    }
                    for snapshot_file in snapshot_files
                ]
            },
        ).consume()

        parsed_files = [snapshot_file.parsed_file for snapshot_file in snapshot_files if snapshot_file.parsed_file]
        if parsed_files:
            Neo4jGraphWriter._write_parsed_files(session, repository, tuple(parsed_files))

    @staticmethod
    def _write_parsed_files(
        session: object,
        repository: RepositoryRecord,
        parsed_files: tuple[ParsedFileRecord, ...],
    ) -> None:
        symbol_rows = []
        parent_rows = []
        import_rows = []
        for parsed_file in parsed_files:
            file_id = f"{repository.id}:{parsed_file.path}"
            for symbol in parsed_file.symbols:
                symbol_rows.append(
                    {
                        "id": symbol_node_id(repository.id, symbol.id),
                        "repository_id": repository.id,
                        "source_symbol_id": symbol.id,
                        "path": symbol.path,
                        "language": symbol.language.value,
                        "kind": symbol.kind.value,
                        "name": symbol.name,
                        "qualified_name": symbol.qualified_name,
                        "start_line": symbol.start_line,
                        "end_line": symbol.end_line,
                        "file_id": file_id,
                    }
                )
                if symbol.parent_symbol_id is not None:
                    parent_rows.append(
                        {
                            "child_id": symbol_node_id(repository.id, symbol.id),
                            "parent_id": symbol_node_id(repository.id, symbol.parent_symbol_id),
                        }
                    )
            for import_record in parsed_file.imports:
                import_rows.append(
                    {
                        "file_id": f"{repository.id}:{import_record.importer_path}",
                        "module_id": imported_module_node_id(
                            repository.id,
                            import_record.imported_module,
                        ),
                        "module_name": import_record.imported_module,
                        "repository_id": repository.id,
                        "language": import_record.language.value,
                        "imported_symbol": import_record.imported_symbol,
                        "is_from_import": import_record.is_from_import,
                    }
                )

        if symbol_rows:
            session.run(
                """
                UNWIND $rows AS row
                MERGE (symbol:Symbol {id: row.id})
                SET symbol.repository_id = row.repository_id,
                    symbol.source_symbol_id = row.source_symbol_id,
                    symbol.path = row.path,
                    symbol.language = row.language,
                    symbol.kind = row.kind,
                    symbol.name = row.name,
                    symbol.qualified_name = row.qualified_name,
                    symbol.start_line = row.start_line,
                    symbol.end_line = row.end_line
                WITH row, symbol
                MATCH (file:File {id: row.file_id})
                MERGE (file)-[:DECLARES]->(symbol)
                """,
                {"rows": symbol_rows},
            ).consume()

        if parent_rows:
            session.run(
                """
                UNWIND $rows AS row
                MATCH (child:Symbol {id: row.child_id})
                MATCH (parent:Symbol {id: row.parent_id})
                MERGE (child)-[:BELONGS_TO]->(parent)
                """,
                {"rows": parent_rows},
            ).consume()

        if import_rows:
            session.run(
                """
                UNWIND $rows AS row
                MATCH (file:File {id: row.file_id})
                MERGE (module:ImportedModule {id: row.module_id})
                SET module.repository_id = row.repository_id,
                    module.name = row.module_name
                MERGE (file)-[rel:IMPORTS]->(module)
                SET rel.language = row.language,
                    rel.imported_symbol = row.imported_symbol,
                    rel.is_from_import = row.is_from_import
                """,
                {"rows": import_rows},
            ).consume()

    @staticmethod
    def _write_symbol_deltas(
        session: object,
        repository_id: str,
        revision_id: str,
        symbol_deltas: tuple[SymbolDeltaRecord, ...],
    ) -> None:
        grouped: dict[SymbolDeltaKind, list[dict[str, object]]] = {
            SymbolDeltaKind.ADDED: [],
            SymbolDeltaKind.REMOVED: [],
            SymbolDeltaKind.MODIFIED: [],
        }
        for symbol_delta in symbol_deltas:
            grouped[symbol_delta.kind].append(
                {
                    "revision_id": revision_id,
                    "symbol_id": symbol_node_id(repository_id, symbol_delta.symbol.id),
                    "repository_id": repository_id,
                    "source_symbol_id": symbol_delta.symbol.id,
                    "path": symbol_delta.symbol.path,
                    "language": symbol_delta.symbol.language.value,
                    "kind": symbol_delta.symbol.kind.value,
                    "name": symbol_delta.symbol.name,
                    "qualified_name": symbol_delta.symbol.qualified_name,
                    "start_line": symbol_delta.symbol.start_line,
                    "end_line": symbol_delta.symbol.end_line,
                }
            )

        rel_type_map = {
            SymbolDeltaKind.ADDED: "ADDS_SYMBOL",
            SymbolDeltaKind.REMOVED: "REMOVES_SYMBOL",
            SymbolDeltaKind.MODIFIED: "MODIFIES_SYMBOL",
        }
        for delta_kind, rows in grouped.items():
            if not rows:
                continue
            rel_type = rel_type_map[delta_kind]
            session.run(
                f"""
                UNWIND $rows AS row
                MATCH (rev:Revision {{id: row.revision_id}})
                MERGE (symbol:Symbol {{id: row.symbol_id}})
                ON CREATE SET symbol.repository_id = row.repository_id,
                              symbol.source_symbol_id = row.source_symbol_id,
                              symbol.path = row.path,
                              symbol.language = row.language,
                              symbol.kind = row.kind,
                              symbol.name = row.name,
                              symbol.qualified_name = row.qualified_name,
                              symbol.start_line = row.start_line,
                              symbol.end_line = row.end_line
                MERGE (rev)-[:{rel_type}]->(symbol)
                """,
                {"rows": rows},
            ).consume()

    @staticmethod
    def _write_semantics(
        session: object,
        repository_id: str,
        revision_id: str,
        semantic: object,
    ) -> None:
        if semantic.change_intents:
            session.run(
                """
                UNWIND $rows AS row
                MATCH (rev:Revision {id: row.revision_id})
                MERGE (intent:ChangeIntent {id: row.intent_id})
                SET intent.repository_id = row.repository_id,
                    intent.name = row.name
                MERGE (rev)-[:CLASSIFIED_AS]->(intent)
                """,
                {
                    "rows": [
                        {
                            "revision_id": revision_id,
                            "repository_id": repository_id,
                            "intent_id": change_intent_node_id(repository_id, name),
                            "name": name,
                        }
                        for name in semantic.change_intents
                    ]
                },
            ).consume()
        if semantic.features:
            session.run(
                """
                UNWIND $rows AS row
                MATCH (rev:Revision {id: row.revision_id})
                MERGE (feature:Feature {id: row.feature_id})
                SET feature.repository_id = row.repository_id,
                    feature.name = row.name
                MERGE (rev)-[:AFFECTS_FEATURE]->(feature)
                """,
                {
                    "rows": [
                        {
                            "revision_id": revision_id,
                            "repository_id": repository_id,
                            "feature_id": feature_node_id(repository_id, name),
                            "name": name,
                        }
                        for name in semantic.features
                    ]
                },
            ).consume()
        if semantic.subsystems:
            session.run(
                """
                UNWIND $rows AS row
                MATCH (rev:Revision {id: row.revision_id})
                MERGE (subsystem:Subsystem {id: row.subsystem_id})
                SET subsystem.repository_id = row.repository_id,
                    subsystem.name = row.name
                MERGE (rev)-[:AFFECTS_SUBSYSTEM]->(subsystem)
                """,
                {
                    "rows": [
                        {
                            "revision_id": revision_id,
                            "repository_id": repository_id,
                            "subsystem_id": subsystem_node_id(repository_id, row_name),
                            "name": row_name,
                        }
                        for row_name in semantic.subsystems
                    ]
                },
            ).consume()

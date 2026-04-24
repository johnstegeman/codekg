from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from neo4j import GraphDatabase

from codekg.config import Settings


class QueryOutputFormat(StrEnum):
    TEXT = "text"
    JSON = "json"
    CSV = "csv"


@dataclass(frozen=True)
class QueryPreset:
    name: str
    description: str
    cypher: str


@dataclass(frozen=True)
class QueryResult:
    preset: str
    columns: tuple[str, ...]
    rows: tuple[dict[str, object], ...]


@dataclass(frozen=True)
class RepositoryListItem:
    repo_id: str
    path: str
    vcs_backend: str


QUERY_PRESETS: tuple[QueryPreset, ...] = (
    QueryPreset(
        name="repo-summary",
        description="High-level counts for one repository.",
        cypher="""
        MATCH (repo:Repository {id: $repo_id})
        RETURN
          repo.id AS repo_id,
          size((repo)-[:HAS_REVISION]->()) AS revisions,
          size((repo)-[:HAS_SNAPSHOT]->()) AS snapshots,
          size((repo)-[:HAS_REVISION]->(:Revision)-[:TOUCHES]->()) AS touched_files,
          size((repo)-[:HAS_SNAPSHOT]->(:Snapshot)-[:CONTAINS_FILE]->()) AS snapshot_files,
          size((repo)-[:HAS_SNAPSHOT]->(:Snapshot)-[:CONTAINS_FILE]->(:File)-[:DECLARES]->()) AS symbol_declarations,
          size((repo)-[:HAS_REVISION]->(:Revision)-[:CLASSIFIED_AS]->()) AS classified_revisions
        """,
    ),
    QueryPreset(
        name="subsystem-churn",
        description="Top subsystems by number of affecting revisions.",
        cypher="""
        MATCH (:Repository {id: $repo_id})-[:HAS_REVISION]->(:Revision)-[:AFFECTS_SUBSYSTEM]->(subsystem:Subsystem)
        WITH subsystem.name AS subsystem, count(*) AS revision_count
        RETURN subsystem, revision_count
        ORDER BY revision_count DESC, subsystem ASC
        LIMIT $limit
        """,
    ),
    QueryPreset(
        name="recent-features",
        description="Features inferred from revisions in timestamp order.",
        cypher="""
        MATCH (:Repository {id: $repo_id})-[:HAS_REVISION]->(rev:Revision)-[:AFFECTS_FEATURE]->(feature:Feature)
        RETURN rev.vcs_revision_id AS revision_id, rev.timestamp AS timestamp, feature.name AS feature
        ORDER BY rev.timestamp DESC, feature.name ASC
        LIMIT $limit
        """,
    ),
    QueryPreset(
        name="language-breakdown",
        description="Snapshot file counts grouped by parseable language.",
        cypher="""
        MATCH (:Repository {id: $repo_id})-[:HAS_SNAPSHOT]->(:Snapshot)-[:CONTAINS_FILE]->(file:File)
        WITH coalesce(file.parseable_language, "unparsed") AS language, count(*) AS file_count
        RETURN language, file_count
        ORDER BY file_count DESC, language ASC
        LIMIT $limit
        """,
    ),
    QueryPreset(
        name="hot-symbols",
        description="Symbols with the most change edges in one repository.",
        cypher="""
        MATCH (:Repository {id: $repo_id})-[:HAS_REVISION]->(:Revision)-[rel:ADDS_SYMBOL|MODIFIES_SYMBOL|REMOVES_SYMBOL]->(symbol:Symbol)
        WITH symbol.qualified_name AS symbol, count(rel) AS change_count
        RETURN symbol, change_count
        ORDER BY change_count DESC, symbol ASC
        LIMIT $limit
        """,
    ),
    QueryPreset(
        name="revision-activity",
        description="Most active revisions by touched file count.",
        cypher="""
        MATCH (:Repository {id: $repo_id})-[:HAS_REVISION]->(rev:Revision)
        OPTIONAL MATCH (rev)-[:TOUCHES]->(file:File)
        WITH rev, count(file) AS touched_file_count
        RETURN rev.vcs_revision_id AS revision_id, rev.timestamp AS timestamp, rev.summary AS summary, touched_file_count
        ORDER BY touched_file_count DESC, rev.timestamp DESC
        LIMIT $limit
        """,
    ),
)


def available_query_presets() -> tuple[QueryPreset, ...]:
    return QUERY_PRESETS


def run_preset_query(
    settings: Settings,
    *,
    preset_name: str,
    repo_id: str,
    limit: int,
) -> QueryResult:
    preset = _preset_by_name(preset_name)
    with GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
    ) as driver:
        with driver.session(database=settings.neo4j_database) as session:
            result = session.run(
                preset.cypher,
                {
                    "repo_id": repo_id,
                    "limit": limit,
                },
            )
            rows = tuple(dict(record.data()) for record in result)
            columns = tuple(result.keys())
    return QueryResult(
        preset=preset.name,
        columns=columns,
        rows=rows,
    )


def list_repositories(settings: Settings) -> tuple[RepositoryListItem, ...]:
    with GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
    ) as driver:
        with driver.session(database=settings.neo4j_database) as session:
            result = session.run(
                """
                MATCH (repo:Repository)
                RETURN repo.id AS repo_id, repo.path AS path, repo.vcs_backend AS vcs_backend
                ORDER BY repo.id ASC
                """
            )
            return tuple(
                RepositoryListItem(
                    repo_id=row["repo_id"],
                    path=row["path"],
                    vcs_backend=row["vcs_backend"],
                )
                for row in result
            )


def _preset_by_name(name: str) -> QueryPreset:
    for preset in QUERY_PRESETS:
        if preset.name == name:
            return preset
    supported = ", ".join(preset.name for preset in QUERY_PRESETS)
    raise ValueError(f"Unknown preset '{name}'. Supported presets: {supported}")

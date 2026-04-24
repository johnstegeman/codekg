from __future__ import annotations

from dataclasses import dataclass

from neo4j import GraphDatabase

from codekg.config import Settings


@dataclass(frozen=True)
class Neo4jConnectivityResult:
    status: str
    address: str
    agent: str | None
    protocol_version: str | None


def schema_statements() -> tuple[str, ...]:
    return (
        "DROP CONSTRAINT change_intent_name_unique IF EXISTS",
        "CREATE CONSTRAINT repository_id_unique IF NOT EXISTS FOR (n:Repository) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT revision_id_unique IF NOT EXISTS FOR (n:Revision) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT snapshot_id_unique IF NOT EXISTS FOR (n:Snapshot) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT file_id_unique IF NOT EXISTS FOR (n:File) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT symbol_id_unique IF NOT EXISTS FOR (n:Symbol) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT imported_module_id_unique IF NOT EXISTS FOR (n:ImportedModule) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT subsystem_id_unique IF NOT EXISTS FOR (n:Subsystem) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT feature_id_unique IF NOT EXISTS FOR (n:Feature) REQUIRE n.id IS UNIQUE",
        "CREATE CONSTRAINT change_intent_id_unique IF NOT EXISTS FOR (n:ChangeIntent) REQUIRE n.id IS UNIQUE",
        "CREATE INDEX revision_timestamp IF NOT EXISTS FOR (n:Revision) ON (n.timestamp)",
        "CREATE INDEX revision_vcs_revision_id IF NOT EXISTS FOR (n:Revision) ON (n.vcs_revision_id)",
        "CREATE INDEX file_path IF NOT EXISTS FOR (n:File) ON (n.path)",
        "CREATE INDEX symbol_qualified_name IF NOT EXISTS FOR (n:Symbol) ON (n.qualified_name)",
        "CREATE INDEX symbol_kind IF NOT EXISTS FOR (n:Symbol) ON (n.kind)",
        "CREATE INDEX imported_module_name IF NOT EXISTS FOR (n:ImportedModule) ON (n.name)",
        "CREATE INDEX change_intent_name IF NOT EXISTS FOR (n:ChangeIntent) ON (n.name)",
        "CREATE INDEX subsystem_name IF NOT EXISTS FOR (n:Subsystem) ON (n.name)",
        "CREATE INDEX feature_name IF NOT EXISTS FOR (n:Feature) ON (n.name)",
    )


def check_neo4j_connectivity(settings: Settings) -> Neo4jConnectivityResult:
    with GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
    ) as driver:
        driver.verify_connectivity()
        server_info = driver.get_server_info()
        return Neo4jConnectivityResult(
            status="ok",
            address=str(server_info.address),
            agent=server_info.agent,
            protocol_version=str(server_info.protocol_version),
        )


def initialize_schema(settings: Settings) -> tuple[str, ...]:
    statements = schema_statements()
    with GraphDatabase.driver(
        settings.neo4j_uri,
        auth=(settings.neo4j_username, settings.neo4j_password.get_secret_value()),
    ) as driver:
        with driver.session(database=settings.neo4j_database) as session:
            for statement in statements:
                session.run(statement).consume()
    return statements

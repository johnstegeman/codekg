from __future__ import annotations

from codekg.config import Settings
from codekg.neo4j_client import check_neo4j_connectivity, initialize_schema, schema_statements


def test_check_neo4j_connectivity(monkeypatch) -> None:
    class FakeServerInfo:
        address = "localhost:7687"
        agent = "Neo4j/5.27"
        protocol_version = (6, 0)

    class FakeDriver:
        def __enter__(self) -> "FakeDriver":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def verify_connectivity(self) -> None:
            return None

        def get_server_info(self) -> FakeServerInfo:
            return FakeServerInfo()

    captured: dict[str, object] = {}

    def fake_driver(uri: str, auth: tuple[str, str]) -> FakeDriver:
        captured["uri"] = uri
        captured["auth"] = auth
        return FakeDriver()

    monkeypatch.setattr("codekg.neo4j_client.GraphDatabase.driver", fake_driver)

    result = check_neo4j_connectivity(
        Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        )
    )

    assert captured["uri"] == "bolt://localhost:7687"
    assert captured["auth"] == ("neo4j", "secret")
    assert result.status == "ok"
    assert result.address == "localhost:7687"
    assert result.agent == "Neo4j/5.27"
    assert result.protocol_version == "(6, 0)"


def test_initialize_schema_executes_all_statements(monkeypatch) -> None:
    class FakeResult:
        def consume(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.statements: list[str] = []

        def __enter__(self) -> "FakeSession":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def run(self, statement: str) -> FakeResult:
            self.statements.append(statement)
            return FakeResult()

    class FakeDriver:
        def __init__(self) -> None:
            self.session_instance = FakeSession()
            self.database: str | None = None

        def __enter__(self) -> "FakeDriver":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def session(self, *, database: str) -> FakeSession:
            self.database = database
            return self.session_instance

    fake_driver = FakeDriver()

    def driver_factory(uri: str, auth: tuple[str, str]) -> FakeDriver:
        return fake_driver

    monkeypatch.setattr("codekg.neo4j_client.GraphDatabase.driver", driver_factory)

    statements = initialize_schema(
        Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        )
    )

    assert statements == schema_statements()
    assert fake_driver.database == "neo4j"
    assert fake_driver.session_instance.statements == list(schema_statements())


def test_schema_statements_drop_legacy_change_intent_constraint_first() -> None:
    statements = schema_statements()

    assert statements[0] == "DROP CONSTRAINT change_intent_name_unique IF EXISTS"

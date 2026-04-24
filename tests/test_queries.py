from __future__ import annotations

import pytest

from codekg.config import Settings
from codekg.queries import available_query_presets, list_repositories, run_preset_query


def test_available_query_presets_includes_v1_presets() -> None:
    preset_names = [preset.name for preset in available_query_presets()]

    assert preset_names == [
        "repo-summary",
        "subsystem-churn",
        "recent-features",
        "language-breakdown",
        "hot-symbols",
        "revision-activity",
    ]


def test_run_preset_query(monkeypatch) -> None:
    class FakeRecord:
        def __init__(self, values: dict[str, object]) -> None:
            self._values = values

        def data(self) -> dict[str, object]:
            return self._values

    class FakeResult:
        def __iter__(self):
            return iter(
                [
                    FakeRecord({"subsystem": "src", "revision_count": 7}),
                    FakeRecord({"subsystem": "docs", "revision_count": 2}),
                ]
            )

        def keys(self) -> list[str]:
            return ["subsystem", "revision_count"]

    class FakeSession:
        def __enter__(self) -> "FakeSession":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def run(self, cypher: str, params: dict[str, object]) -> FakeResult:
            assert "AFFECTS_SUBSYSTEM" in cypher
            assert params == {"repo_id": "repo-id", "limit": 5}
            return FakeResult()

    class FakeDriver:
        def __enter__(self) -> "FakeDriver":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def session(self, *, database: str) -> FakeSession:
            assert database == "neo4j"
            return FakeSession()

    monkeypatch.setattr("codekg.queries.GraphDatabase.driver", lambda uri, auth: FakeDriver())

    result = run_preset_query(
        Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
        preset_name="subsystem-churn",
        repo_id="repo-id",
        limit=5,
    )

    assert result.preset == "subsystem-churn"
    assert result.columns == ("subsystem", "revision_count")
    assert result.rows == (
        {"subsystem": "src", "revision_count": 7},
        {"subsystem": "docs", "revision_count": 2},
    )


def test_run_preset_query_rejects_unknown_preset() -> None:
    with pytest.raises(ValueError, match="Unknown preset"):
        run_preset_query(
            Settings(
                neo4j_uri="bolt://localhost:7687",
                neo4j_username="neo4j",
                neo4j_password="secret",
            ),
            preset_name="bad-preset",
            repo_id="repo-id",
            limit=5,
        )


def test_list_repositories(monkeypatch) -> None:
    class FakeResult:
        def __iter__(self):
            return iter(
                [
                    {
                        "repo_id": "repo-a",
                        "path": "/tmp/repo-a",
                        "vcs_backend": "jj",
                    },
                    {
                        "repo_id": "repo-b",
                        "path": "/tmp/repo-b",
                        "vcs_backend": "git",
                    },
                ]
            )

    class FakeSession:
        def __enter__(self) -> "FakeSession":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def run(self, cypher: str) -> FakeResult:
            assert "MATCH (repo:Repository)" in cypher
            return FakeResult()

    class FakeDriver:
        def __enter__(self) -> "FakeDriver":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def session(self, *, database: str) -> FakeSession:
            assert database == "neo4j"
            return FakeSession()

    monkeypatch.setattr("codekg.queries.GraphDatabase.driver", lambda uri, auth: FakeDriver())

    result = list_repositories(
        Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        )
    )

    assert [(item.repo_id, item.vcs_backend) for item in result] == [
        ("repo-a", "jj"),
        ("repo-b", "git"),
    ]

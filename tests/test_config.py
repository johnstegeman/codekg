from __future__ import annotations

from pathlib import Path

from codekg.config import load_settings


def test_load_settings_from_dotenv(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NEO4J_URI", raising=False)
    monkeypatch.delenv("NEO4J_USERNAME", raising=False)
    monkeypatch.delenv("NEO4J_PASSWORD", raising=False)
    load_settings.cache_clear()
    (tmp_path / ".env").write_text(
        "\n".join(
            [
                "NEO4J_URI=bolt://localhost:7687",
                "NEO4J_USERNAME=neo4j",
                "NEO4J_PASSWORD=secret",
            ]
        )
    )

    settings = load_settings()

    assert settings.neo4j_uri == "bolt://localhost:7687"
    assert settings.neo4j_username == "neo4j"
    assert settings.neo4j_password.get_secret_value() == "secret"
    assert settings.neo4j_database == "neo4j"

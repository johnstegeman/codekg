from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from codekg.cli import app, main
from codekg.config import Settings
from codekg.domain.graph import (
    FileKind,
    FileTouchRecord,
    IngestHistoryRecord,
    RepositoryRecord,
    SnapshotScope,
)
from codekg.domain.language import ParseableLanguage
from codekg.domain.vcs import RevisionMeta, VcsBackend
from codekg.domain.vcs import ChangedFileStatus
from codekg.neo4j_client import Neo4jConnectivityResult
from codekg.queries import QueryResult, RepositoryListItem

runner = CliRunner()


def test_config_command_hides_password(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )

    result = runner.invoke(app, ["config"])

    assert result.exit_code == 0
    assert "neo4j_uri=bolt://localhost:7687" in result.stdout
    assert "neo4j_username=neo4j" in result.stdout
    assert (
        "parseable_languages=cypher,typescript,javascript,python,swift,rust"
        in result.stdout
    )
    assert "secret" not in result.stdout


def test_doctor_neo4j_command(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.check_neo4j_connectivity",
        lambda settings: Neo4jConnectivityResult(
            status="ok",
            address="localhost:7687",
            agent="Neo4j/5.27",
            protocol_version="(6, 0)",
        ),
    )

    result = runner.invoke(app, ["doctor", "neo4j"])

    assert result.exit_code == 0
    assert "status=ok" in result.stdout
    assert "address=localhost:7687" in result.stdout
    assert "server_agent=Neo4j/5.27" in result.stdout


def test_schema_init_command(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.initialize_schema",
        lambda settings: ("CREATE INDEX one", "CREATE INDEX two"),
    )

    result = runner.invoke(app, ["schema", "init"])

    assert result.exit_code == 0
    assert "status=ok" in result.stdout
    assert "statements=2" in result.stdout


def test_query_command_lists_presets() -> None:
    result = runner.invoke(app, ["query", "--repo-id", "repo-id", "--list-presets"])

    assert result.exit_code == 0
    assert "repo-summary:" in result.stdout
    assert "subsystem-churn:" in result.stdout


def test_query_command_outputs_text(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.run_preset_query",
        lambda settings, *, preset_name, repo_id, limit: QueryResult(
            preset=preset_name,
            columns=("subsystem", "revision_count"),
            rows=({"subsystem": "src", "revision_count": 5},),
        ),
    )

    result = runner.invoke(
        app,
        ["query", "--repo-id", "repo-id", "--preset", "subsystem-churn", "--limit", "5"],
    )

    assert result.exit_code == 0
    assert "preset=subsystem-churn" in result.stdout
    assert "rows=1" in result.stdout
    assert "columns=subsystem,revision_count" in result.stdout
    assert "subsystem=src revision_count=5" in result.stdout


def test_query_command_outputs_json(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.run_preset_query",
        lambda settings, *, preset_name, repo_id, limit: QueryResult(
            preset=preset_name,
            columns=("repo_id", "revisions"),
            rows=({"repo_id": repo_id, "revisions": 13},),
        ),
    )

    result = runner.invoke(
        app,
        [
            "query",
            "--repo-id",
            "repo-id",
            "--preset",
            "repo-summary",
            "--output",
            "json",
        ],
    )

    assert result.exit_code == 0
    assert '"preset": "repo-summary"' in result.stdout
    assert '"repo_id": "repo-id"' in result.stdout
    assert '"revisions": 13' in result.stdout


def test_query_command_outputs_csv(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.run_preset_query",
        lambda settings, *, preset_name, repo_id, limit: QueryResult(
            preset=preset_name,
            columns=("language", "file_count"),
            rows=(
                {"language": "swift", "file_count": 12},
                {"language": "unparsed", "file_count": 3},
            ),
        ),
    )

    result = runner.invoke(
        app,
        [
            "query",
            "--repo-id",
            "repo-id",
            "--preset",
            "language-breakdown",
            "--output",
            "csv",
        ],
    )

    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        "language,file_count",
        "swift,12",
        "unparsed,3",
    ]


def test_query_command_rejects_unknown_preset(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )

    def raise_unknown(settings, *, preset_name, repo_id, limit):
        raise ValueError("Unknown preset 'bad'. Supported presets: repo-summary")

    monkeypatch.setattr("codekg.cli.run_preset_query", raise_unknown)

    result = runner.invoke(app, ["query", "--repo-id", "repo-id", "--preset", "bad"])

    assert result.exit_code != 0
    assert "Unknown preset 'bad'" in result.output


def test_repos_command(monkeypatch) -> None:
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.list_repositories",
        lambda settings: (
            RepositoryListItem(
                repo_id="repo-a",
                path="/tmp/repo-a",
                vcs_backend="jj",
            ),
            RepositoryListItem(
                repo_id="repo-b",
                path="/tmp/repo-b",
                vcs_backend="git",
            ),
        ),
    )

    result = runner.invoke(app, ["repos"])

    assert result.exit_code == 0
    assert "repositories=2" in result.stdout
    assert "repo_id=repo-a vcs=jj path=/tmp/repo-a" in result.stdout
    assert "repo_id=repo-b vcs=git path=/tmp/repo-b" in result.stdout


def test_inspect_revs_command(monkeypatch, tmp_path: Path) -> None:
    class FakeAdapter:
        def list_revisions(
            self,
            repo_path: Path,
            *,
            limit: int,
            revision: str | None = None,
            from_revision: str | None = None,
            to_revision: str | None = None,
        ) -> list[RevisionMeta]:
            assert repo_path == tmp_path
            assert limit == 2
            assert revision is None
            assert from_revision is None
            assert to_revision is None
            return [
                RevisionMeta(
                    revision_id="deadbeef",
                    parents=("base",),
                    author_name="Alice",
                    author_email="alice@example.com",
                    timestamp="2026-04-24T12:00:00Z",
                    summary="Add parser",
                    change_id="zzzz",
                )
            ]

    monkeypatch.setattr("codekg.cli.detect_backend", lambda repo: VcsBackend.JJ)
    monkeypatch.setattr("codekg.cli.build_vcs_adapter", lambda repo, backend: FakeAdapter())

    result = runner.invoke(
        app,
        ["inspect-revs", "--repo", str(tmp_path), "--limit", "2"],
    )

    assert result.exit_code == 0
    assert "backend=jj" in result.stdout
    assert "revisions=1" in result.stdout
    assert "zzzz 2026-04-24T12:00:00Z Add parser" in result.stdout


def test_ingest_command(monkeypatch, tmp_path: Path) -> None:
    repository = RepositoryRecord(
        id="repo-id",
        path=str(tmp_path),
        backend=VcsBackend.JJ,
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
                change_id="zzzz",
            ),
            touched_files=(
                FileTouchRecord(
                    path="src/app.py",
                    status=ChangedFileStatus.ADDED,
                    kind=FileKind.SOURCE,
                    language=ParseableLanguage.PYTHON,
                    old_path=None,
                ),
            ),
        )
    ]
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.ingest_history",
        lambda settings, repo, *, vcs, limit, revision=None, from_revision=None, to_revision=None, snapshot_scope=None: (
            repository,
            records,
        )
        if snapshot_scope == SnapshotScope.TOUCHED
        else (_ for _ in ()).throw(AssertionError("unexpected snapshot scope")),
    )

    result = runner.invoke(app, ["ingest", "--repo", str(tmp_path), "--limit", "10"])

    assert result.exit_code == 0
    assert "status=ok" in result.stdout
    assert "repository_id=repo-id" in result.stdout
    assert "revisions=1" in result.stdout
    assert "touched_files=1" in result.stdout


def test_ingest_command_supports_full_snapshot_scope(monkeypatch, tmp_path: Path) -> None:
    repository = RepositoryRecord(id="repo-id", path=str(tmp_path), backend=VcsBackend.JJ)
    monkeypatch.setattr(
        "codekg.cli.load_settings",
        lambda: Settings(
            neo4j_uri="bolt://localhost:7687",
            neo4j_username="neo4j",
            neo4j_password="secret",
        ),
    )
    monkeypatch.setattr(
        "codekg.cli.ingest_history",
        lambda settings, repo, *, vcs, limit, revision=None, from_revision=None, to_revision=None, snapshot_scope=None: (
            repository,
            [],
        )
        if snapshot_scope == SnapshotScope.FULL
        else (_ for _ in ()).throw(AssertionError("unexpected snapshot scope")),
    )

    result = runner.invoke(
        app,
        ["ingest", "--repo", str(tmp_path), "--snapshot-scope", "full"],
    )

    assert result.exit_code == 0
    assert "revisions=0" in result.stdout


def test_inspect_revs_command_supports_revision_range(monkeypatch, tmp_path: Path) -> None:
    class FakeAdapter:
        def list_revisions(
            self,
            repo_path: Path,
            *,
            limit: int,
            revision: str | None = None,
            from_revision: str | None = None,
            to_revision: str | None = None,
        ) -> list[RevisionMeta]:
            assert repo_path == tmp_path
            assert limit == 3
            assert revision is None
            assert from_revision == "from-rev"
            assert to_revision == "to-rev"
            return []

    monkeypatch.setattr("codekg.cli.detect_backend", lambda repo: VcsBackend.JJ)
    monkeypatch.setattr("codekg.cli.build_vcs_adapter", lambda repo, backend: FakeAdapter())

    result = runner.invoke(
        app,
        [
            "inspect-revs",
            "--repo",
            str(tmp_path),
            "--limit",
            "3",
            "--from-revision",
            "from-rev",
            "--to-revision",
            "to-rev",
        ],
    )

    assert result.exit_code == 0
    assert "revisions=0" in result.stdout


def test_revision_selection_rejects_mixed_modes(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "inspect-revs",
            "--repo",
            str(tmp_path),
            "--revision",
            "one",
            "--from-revision",
            "two",
        ],
    )

    assert result.exit_code != 0
    assert "either --revision or --from-revision/--to-revision" in result.output


def test_main_invokes_typer_app(monkeypatch) -> None:
    called = {"value": False}

    def fake_app() -> None:
        called["value"] = True

    monkeypatch.setattr("codekg.cli.app", fake_app)

    main()

    assert called["value"] is True

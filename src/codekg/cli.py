from __future__ import annotations

import csv
import json
import io
from pathlib import Path

import typer

from codekg.domain.graph import SnapshotScope
from codekg.domain.vcs import VcsBackend
from codekg.config import Settings, load_settings
from codekg.graph import ingest_history
from codekg.neo4j_client import check_neo4j_connectivity, initialize_schema
from codekg.parsers import default_parser_registry
from codekg.queries import (
    QueryOutputFormat,
    available_query_presets,
    list_repositories,
    run_preset_query,
)
from codekg.vcs import build_vcs_adapter, detect_backend

app = typer.Typer(
    help="Build and inspect a codebase knowledge graph from repository structure and history."
)
doctor_app = typer.Typer(help="Run environment and connectivity checks.")
schema_app = typer.Typer(help="Manage graph schema objects in Neo4j.")
app.add_typer(doctor_app, name="doctor")
app.add_typer(schema_app, name="schema")


@app.command()
def config() -> None:
    """Show non-secret configuration state."""
    settings = load_settings()
    parser_registry = default_parser_registry()
    typer.echo(f"neo4j_uri={settings.neo4j_uri}")
    typer.echo(f"neo4j_username={settings.neo4j_username}")
    typer.echo(f"neo4j_database={settings.neo4j_database}")
    typer.echo(
        "parseable_languages="
        + ",".join(language.value for language in parser_registry.supported_languages)
    )


@app.command("inspect-revs")
def inspect_revs(
    repo: Path = typer.Option(..., exists=True, file_okay=False, dir_okay=True),
    vcs: VcsBackend = typer.Option(VcsBackend.AUTO),
    limit: int = typer.Option(10, min=1),
    revision: str | None = typer.Option(None),
    from_revision: str | None = typer.Option(None, "--from-revision"),
    to_revision: str | None = typer.Option(None, "--to-revision"),
) -> None:
    """Inspect recent revisions from a target repository."""
    _validate_revision_selection(revision, from_revision, to_revision)
    backend = detect_backend(repo) if vcs == VcsBackend.AUTO else vcs
    adapter = build_vcs_adapter(repo, backend)
    revisions = adapter.list_revisions(
        repo,
        limit=limit,
        revision=revision,
        from_revision=from_revision,
        to_revision=to_revision,
    )
    typer.echo(f"backend={backend}")
    typer.echo(f"revisions={len(revisions)}")
    for item in revisions:
        label = item.change_id or item.revision_id
        typer.echo(f"{label} {item.timestamp} {item.summary}")


@app.command("ingest")
def ingest(
    repo: Path = typer.Option(..., exists=True, file_okay=False, dir_okay=True),
    vcs: VcsBackend = typer.Option(VcsBackend.AUTO),
    limit: int = typer.Option(10, min=1),
    revision: str | None = typer.Option(None),
    from_revision: str | None = typer.Option(None, "--from-revision"),
    to_revision: str | None = typer.Option(None, "--to-revision"),
    snapshot_scope: SnapshotScope = typer.Option(
        SnapshotScope.TOUCHED,
        "--snapshot-scope",
    ),
) -> None:
    """Ingest repository, revision, and changed-file history into Neo4j."""
    _validate_revision_selection(revision, from_revision, to_revision)
    settings = load_settings()
    repository, records = ingest_history(
        settings,
        repo,
        vcs=vcs,
        limit=limit,
        revision=revision,
        from_revision=from_revision,
        to_revision=to_revision,
        snapshot_scope=snapshot_scope,
    )
    typer.echo("status=ok")
    typer.echo(f"repository_id={repository.id}")
    typer.echo(f"revisions={len(records)}")
    typer.echo(f"touched_files={sum(len(record.touched_files) for record in records)}")


@app.command("query")
def query(
    repo_id: str = typer.Option(..., "--repo-id"),
    preset: str | None = typer.Option(None),
    limit: int = typer.Option(10, min=1),
    output: QueryOutputFormat = typer.Option(QueryOutputFormat.TEXT, "--output"),
    list_presets: bool = typer.Option(False, "--list-presets"),
) -> None:
    """Run a preset repository-scoped Cypher query."""
    if list_presets:
        for item in available_query_presets():
            typer.echo(f"{item.name}: {item.description}")
        return
    if preset is None:
        raise typer.BadParameter("Provide --preset or use --list-presets.")
    settings = load_settings()
    try:
        result = run_preset_query(
            settings,
            preset_name=preset,
            repo_id=repo_id,
            limit=limit,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    if output == QueryOutputFormat.JSON:
        typer.echo(
            json.dumps(
                {
                    "preset": result.preset,
                    "columns": result.columns,
                    "rows": result.rows,
                },
                indent=2,
                sort_keys=True,
            )
        )
        return
    if output == QueryOutputFormat.CSV:
        typer.echo(_rows_to_csv(result.columns, result.rows), nl=False)
        return
    typer.echo(f"preset={result.preset}")
    typer.echo(f"rows={len(result.rows)}")
    if not result.rows:
        return
    typer.echo("columns=" + ",".join(result.columns))
    for row in result.rows:
        typer.echo(" ".join(f"{key}={row[key]}" for key in result.columns))


@app.command("repos")
def repos() -> None:
    """List repositories currently present in Neo4j."""
    settings = load_settings()
    rows = list_repositories(settings)
    typer.echo(f"repositories={len(rows)}")
    for row in rows:
        typer.echo(f"repo_id={row.repo_id} vcs={row.vcs_backend} path={row.path}")


@doctor_app.command("neo4j")
def doctor_neo4j() -> None:
    """Verify Neo4j connectivity using environment-backed settings."""
    settings = load_settings()
    result = check_neo4j_connectivity(settings)
    typer.echo(f"status={result.status}")
    typer.echo(f"address={result.address}")
    typer.echo(f"neo4j_database={settings.neo4j_database}")
    if result.agent:
        typer.echo(f"server_agent={result.agent}")
    if result.protocol_version:
        typer.echo(f"protocol_version={result.protocol_version}")


@schema_app.command("init")
def schema_init() -> None:
    """Create required Neo4j constraints and indexes."""
    settings = load_settings()
    statements = initialize_schema(settings)
    typer.echo(f"status=ok")
    typer.echo(f"statements={len(statements)}")


def main() -> None:
    app()


def _validate_revision_selection(
    revision: str | None,
    from_revision: str | None,
    to_revision: str | None,
) -> None:
    if revision is not None and (from_revision is not None or to_revision is not None):
        raise typer.BadParameter(
            "Use either --revision or --from-revision/--to-revision, not both."
        )


def _rows_to_csv(columns: tuple[str, ...], rows: tuple[dict[str, object], ...]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns))
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column) for column in columns})
    return buffer.getvalue()

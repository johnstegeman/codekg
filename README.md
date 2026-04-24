# codekg

`codekg` ingests repository structure and history into Neo4j so someone can understand a codebase over time.

Current V1 scope:
- works against an external repository path
- supports `jj` or `git`
- stores repository-scoped graph entities in Neo4j
- handles mixed-language repositories
- has real structural extraction for `python`, `swift`, `rust`, `typescript`, `javascript`, and `cypher`

## Commands

```bash
uv run codekg doctor neo4j
uv run codekg schema init
uv run codekg inspect-revs --repo ../AeroSpace --vcs jj --from-revision kukzvqnz --to-revision qnkrkwzw
uv run codekg ingest --repo ../AeroSpace --vcs jj --from-revision kukzvqnz --to-revision qnkrkwzw --snapshot-scope full
uv run codekg repos
uv run codekg query --repo-id AeroSpace-01054650f74e --list-presets
uv run codekg query --repo-id AeroSpace-01054650f74e --preset repo-summary
uv run codekg query --repo-id dfiles-5b47b55cce2e --preset subsystem-churn --limit 15
uv run codekg query --repo-id dfiles-5b47b55cce2e --preset language-breakdown --output csv
```

## Query Presets

- `repo-summary`: high-level counts for one repository
- `subsystem-churn`: subsystems with the most affecting revisions
- `recent-features`: inferred features ordered by revision time
- `language-breakdown`: snapshot file counts by parseable language
- `hot-symbols`: symbols with the most add/modify/remove edges
- `revision-activity`: revisions with the highest touched-file counts

## V1 Checklist

- query CLI with preset-based exploration
- repository-scoped identities for all persisted node types
- mixed-language repository handling
- clear docs about supported versus detected languages
- incremental/bounded ingest via revision selection
- schema bootstrap that cleans known legacy global constraints

Still needed before calling it a complete V1:
- better semantic extraction quality
- more progress/reporting for large ingests
- more preset queries and export-friendly output

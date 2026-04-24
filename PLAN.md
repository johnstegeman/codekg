# Codebase Knowledge Graph Tool Plan

## Goal

Build a reusable tool that ingests an arbitrary source repository, extracts structural and historical knowledge, and stores the resulting graph in Neo4j so a developer can understand:

- how the codebase is organized
- how symbols and subsystems relate
- what changed over time
- which changes correspond to user-facing features, bug fixes, refactors, or architectural shifts

The tool must work with either `git` or `jj` as the history backend. The repository being analyzed is external to this tool's own repo.

## Product Shape

This should be a shareable analysis tool, not a one-off script. The tool should support:

- local analysis of a target repository path
- repeatable ingestion runs
- partial re-indexing of recent history
- multiple languages via adapters
- multiple VCS backends via adapters
- Neo4j as the primary storage backend

Initial interface:

```text
codekg ingest --repo /path/to/repo --vcs auto --limit 20
codekg ingest --repo /path/to/repo --from-revision <rev> --to-revision <rev>
codekg query --repo-id <id> --preset subsystem-churn
codekg query --repo-id <id> --preset language-breakdown --output csv
codekg repos
```

## Current Status

Current implementation status:

- V1 core is implemented and working
- graph identities are repository-scoped across repositories
- Neo4j schema bootstrap creates required constraints and indexes and drops one known legacy global constraint
- `jj` and `git` are both supported through CLI-backed adapters
- mixed-language repositories are supported
- structural parsers exist for:
  - Python
  - Swift
  - Rust
  - TypeScript
  - JavaScript
  - Cypher
- revision ingest supports:
  - `--revision`
  - `--from-revision`
  - `--to-revision`
  - `--snapshot-scope touched|full`
- query surface exists with preset queries plus text, JSON, and CSV output
- `codekg repos` lists loaded repositories
- transient Neo4j write deadlocks are retried

Validated on real repositories:

- this repo
- `../AeroSpace` on a bounded `jj` revision range with full snapshots
- `../../dfiles` across full visible history

## V1 Finish Line

Treat V1 as "useful and honest," not "complete."

Required for V1:

- ingest works against external repositories using `git` or `jj`
- graph identities are repository-scoped for every persisted node type
- mixed-language repositories are supported without assuming a single project language
- Python, Swift, Rust, TypeScript, JavaScript, and Cypher have real structural extraction
- query presets exist so users can inspect the graph without writing Cypher first
- docs clearly distinguish:
  - languages that are deeply parsed
  - languages that are only detected or classified
  - semantic inferences that are heuristic

Acceptable in V1:

- heuristic semantic classification
- Neo4j Browser plus CLI as the main exploration surface

Done for V1:

- repository-scoped node IDs for `Revision`, `File`, `Symbol`, `ImportedModule`, `ChangeIntent`, `Feature`, and `Subsystem`
- schema bootstrap and legacy constraint cleanup
- bounded history ingestion for `git` and `jj`
- touched and full snapshot modes
- symbol delta edges for add/remove/modify
- parser coverage for all currently registered languages
- preset query CLI
- repository listing CLI
- JSON and CSV query output

## Non-Goals For V1

- perfect semantic understanding of every language
- perfect rename/move detection for symbols
- full natural-language feature extraction with high confidence
- full UI product; a CLI plus saved Cypher queries is enough initially
- real-time editor integration

## Core Design

Use a layered graph model.

### 1. Code Structure Layer

Nodes:

- `Repository`
- `Snapshot`
- `File`
- `Symbol`
- `Subsystem`

Relationships:

- `Repository` `HAS_SNAPSHOT` `Snapshot`
- `Snapshot` `CONTAINS_FILE` `File`
- `File` `DECLARES` `Symbol`
- `Symbol` `CALLS` `Symbol`
- `Symbol` `REFERENCES` `Symbol`
- `Symbol` `IMPLEMENTS` `Symbol`
- `Symbol` `EXTENDS` `Symbol`
- `Symbol` `BELONGS_TO` `Subsystem`
- `File` `BELONGS_TO` `Subsystem`

### 2. History Layer

Nodes:

- `Revision`
- `Hunk` optional in V1, likely deferred unless needed

Relationships:

- `Repository` `HAS_REVISION` `Revision`
- `Revision` `PARENT` `Revision`
- `Revision` `TOUCHES` `File`
- `Revision` `ADDS_SYMBOL` `Symbol`
- `Revision` `REMOVES_SYMBOL` `Symbol`
- `Revision` `MODIFIES_SYMBOL` `Symbol`

### 3. Semantic Layer

Nodes:

- `Feature`
- `ChangeIntent`

Relationships:

- `Revision` `AFFECTS_FEATURE` `Feature`
- `Revision` `CLASSIFIED_AS` `ChangeIntent`
- `Feature` `BELONGS_TO` `Subsystem`

`ChangeIntent` should begin with a fixed vocabulary:

- `feature`
- `bugfix`
- `refactor`
- `migration`
- `performance`
- `test-only`
- `docs-only`
- `build-or-ci`

## Temporal Model

Do not overwrite history in place.

Use:

- stable logical IDs for `File`, `Symbol`, `Subsystem`, `Feature`
- `Snapshot` nodes keyed by repository plus revision
- relationship properties for temporal context where useful

For V1:

- model each analyzed revision as a `Snapshot`
- connect files and symbols observed in that snapshot
- attach revision deltas separately

This avoids forcing a full bi-temporal model too early while still supporting historical queries.

## Technology Choice

Implement in Python.

Reasons:

- strong support for repository orchestration and subprocess control
- good parser ecosystem
- easy integration with tree-sitter bindings and language-specific tools
- straightforward Neo4j driver support
- low friction for a shareable CLI tool

Suggested stack:

- Python 3.12+
- `typer` for CLI
- `pydantic` for config and typed models
- official `neo4j` Python driver
- `tree_sitter` and selected grammars
- `networkx` only for local graph transformations if needed
- `pytest` for tests

## Architecture

Use adapter-based architecture from the start.

### Packages

```text
codekg/
  cli/
  config/
  domain/
  vcs/
  parsers/
  enrich/
  diff/
  graph/
  queries/
  cache/
  tests/
```

### Major Components

#### VCS Adapter

Interface:

- detect backend: `git`, `jj`
- resolve revisions
- list revisions in a range
- fetch revision metadata
- fetch parent revisions
- list changed files
- materialize a file or tree at a revision

Implementations:

- `GitAdapter`
- `JjAdapter`

CLI should default to `--vcs auto`.

#### Snapshot Extractor

Responsibility:

- build a structural snapshot for a revision or working tree
- parse changed files first for incremental mode
- extract symbols and edges

Parsing strategy:

- primary V1 extractor: lightweight local parsers and regex/AST-based adapters
- optional future enrichment: LSP-based resolver for definitions/references where available

Reason:

LSP alone is not portable enough across arbitrary repos. Local parsing keeps ingestion deterministic and easy to run. LSP can be added later as an enrichment pass.

#### Language Adapter

Interface:

- detect relevant files
- extract top-level and nested symbols
- extract imports/inheritance where applicable
- extract local call/reference edges where feasible
- compute a stable symbol identity

Initial language support:

- Python
- Swift
- Rust
- TypeScript / JavaScript
- Cypher

Add more later through the same interface.

#### Diff Analyzer

Responsibility:

- compare parent and child snapshots
- detect file additions, removals, moves when available
- detect symbol add/remove/modify
- attach revision-to-symbol edges

Heuristics for V1:

- stable symbol key based on file path plus qualified name plus kind
- mark rename/move as remove plus add unless confidence is high
- classify symbol modify if body span or signature changed

#### Semantic Classifier

Responsibility:

- infer `ChangeIntent`
- infer or attach `Feature` and `Subsystem`

V1 inputs:

- commit/change description
- changed paths
- changed public symbols
- test changes
- docs changes
- migrations/config/schema changes

V1 should be heuristic and rule-based. LLM-based enrichment can be added later, but it should not be required for core ingestion.

#### Graph Writer

Responsibility:

- create constraints and indexes
- batch upserts into Neo4j
- separate write phases for repository, revisions, snapshots, structure, and semantic links

Use idempotent writes keyed by stable IDs.

## Stable Identity Rules

These rules matter more than parser sophistication.

Repository:

- canonical repo path or configured repo name

Revision:

- repository-scoped node ID derived from repository ID plus full VCS revision ID

File:

- repository-relative normalized path

Symbol:

- repository ID
- language
- snapshot path context
- qualified name
- symbol kind

For V1, accept that symbol IDs may change across renames or moves. Preserve explicit historical revisions so queries remain useful even with imperfect identity continuity.

## Neo4j Schema

Initial constraints:

- `Repository.id` unique
- `Revision.id` unique
- `Snapshot.id` unique
- `File.id` unique
- `Symbol.id` unique
- `Subsystem.id` unique
- `Feature.id` unique
- `ChangeIntent.id` unique
- `ImportedModule.id` unique

Useful indexes:

- `Revision.timestamp`
- `File.path`
- `Symbol.qualified_name`
- `Symbol.kind`
- `Subsystem.name`
- `Feature.name`
- `ImportedModule.name`
- `ChangeIntent.name`

## V1 Query Targets

The first release should answer these questions well:

- Which subsystems changed most in the last 30 revisions?
- Which revisions changed public APIs?
- What symbols tend to change together?
- What recent changes touched authentication, billing, or another subsystem?
- Which revisions look like bugfixes versus refactors?
- Which files or symbols have the highest churn?
- What languages are materially present in this repository?

## Query Layer

The first V1 query surface should stay repository-scoped and language-agnostic by default so it works on mixed-language repositories.

CLI shape:

```text
codekg query --repo-id <id> --list-presets
codekg query --repo-id <id> --preset repo-summary
codekg query --repo-id <id> --preset subsystem-churn --limit 20
codekg query --repo-id <id> --preset language-breakdown
codekg query --repo-id <id> --preset recent-features --output json
codekg repos
```

Initial preset set:

- `repo-summary`
- `subsystem-churn`
- `recent-features`
- `language-breakdown`
- `hot-symbols`
- `revision-activity`

## Sharp Implementation Plan

### Milestone 0: Repo Setup

Status: complete

Deliverables:

- Python project scaffold
- CLI entrypoint
- config model
- Neo4j connection layer
- test harness

Definition of done:

- `codekg --help` works
- config can be loaded from CLI args and env vars
- integration test can connect to a local Neo4j instance

### Milestone 1: VCS Abstraction

Status: complete

Deliverables:

- `VcsAdapter` interface
- `GitAdapter`
- `JjAdapter`
- auto-detection logic

Core methods:

- `detect(repo_path) -> backend`
- `list_revisions(repo_path, limit, since, until) -> list[RevisionMeta]`
- `get_revision(repo_path, rev) -> RevisionMeta`
- `get_parents(repo_path, rev) -> list[str]`
- `get_changed_files(repo_path, rev) -> list[ChangedFile]`
- `read_file(repo_path, rev, path) -> bytes`

Definition of done:

- same CLI command can inspect either a git or jj repository
- revision DAG and changed files can be loaded for the last N revisions

### Milestone 2: Structural Extraction

Status: complete for V1 scope

Deliverables:

- parser adapter interface
- Python adapter
- TypeScript/JavaScript adapter
- Swift adapter
- Rust adapter
- Cypher adapter
- snapshot builder

Extract at minimum:

- files
- modules
- classes
- functions
- methods
- imports
- inheritance edges when applicable

Definition of done:

- given a repo snapshot, the tool emits normalized symbol records and basic structural edges

### Milestone 3: Neo4j Ingestion

Status: complete for V1 scope

Deliverables:

- graph schema bootstrap
- repository and revision writers
- snapshot, file, symbol, and subsystem writers
- batch upsert implementation

Definition of done:

- one command can ingest a repository plus a small revision range into Neo4j
- rerunning the same command is idempotent

### Milestone 4: Revision-to-Symbol Deltas

Status: complete for V1 scope

Deliverables:

- parent/child snapshot comparison
- revision touch links to files
- add/remove/modify symbol edges
- basic churn metrics

Definition of done:

- recent revisions can be queried for symbol-level changes, not just file-level touches

### Milestone 5: Semantic Classification

Status: complete for V1 scope

Deliverables:

- rule-based `ChangeIntent` classifier
- subsystem inference from path/module ownership
- feature inference from descriptions plus changed public surface area

Definition of done:

- revisions receive at least one classification when confidence is sufficient
- feature links are emitted with confidence scores

### Milestone 6: Query Presets and Export

Status: complete for V1 scope

Deliverables:

- preset Cypher query library
- CLI query command
- JSON export for downstream use

Definition of done:

- a user can run canned queries without writing Cypher

## Recommended Build Order

Historical note:
This build order is now effectively complete. Keep it as a record of how the project was staged.

Build the narrowest useful slice first:

1. ingest revisions from `git` and `jj`
2. ingest changed files
3. parse changed files for Python and TypeScript
4. write repository, revisions, files, symbols, and basic edges to Neo4j
5. compute symbol deltas across the last 10 to 20 revisions
6. add heuristic change classification

Do not start with:

- full LSP integration
- broad language support
- a UI
- hunk-level semantic modeling

## CLI Design

Initial commands:

```text
codekg ingest --repo /repo --vcs auto --limit 20
codekg inspect-revs --repo /repo --limit 20
codekg query --repo-id <id> --preset repo-summary
codekg repos
codekg schema init
```

Later commands:

```text
codekg reindex --repo /repo --since-rev <rev>
codekg export --repo-id <id> --format json
codekg doctor --repo /repo
```

## Testing Strategy

Unit tests:

- VCS adapter parsing
- language adapter extraction
- symbol ID generation
- diff classification
- semantic rules

Integration tests:

- fixture git repo
- fixture jj repo
- ingest 5 to 10 revisions into Neo4j
- validate key node and edge counts
- validate query presets return expected rows

Golden fixtures:

- tiny Python fixture repo
- tiny TypeScript fixture repo
- mixed-history fixture for bugfix/refactor/feature cases

## Open Design Decisions

These remain open for post-V1 work:

1. Whether to materialize full snapshots for every revision or only for selected revisions plus touched files
2. How aggressively to model renames and moves
3. Whether LSP enrichment runs inline during ingestion or as a separate pass
4. Whether `Feature` should be fully inferred or partly user-curated after V1

Current recommendation:

- keep touched snapshots as the default and use full snapshots selectively
- treat rename as remove plus add unless confidence is high
- keep LSP as a separate enrichment pass
- keep `Feature` inference lightweight and confidence-scored

## Suggested V1 Success Criteria

V1 is successful if, for a real repo, a user can:

- ingest the last 20 revisions from either git or jj
- query which subsystems and symbols changed most
- identify likely bugfixes, refactors, and feature work
- navigate from a revision to touched files and symbols
- get a materially better understanding of code structure and recent evolution

These criteria are met for the current implementation.

## Next Steps

If work resumes later, the next valuable items are:

1. Add richer query presets:
   - revision drill-down by revision ID
   - subsystem-to-symbol churn
   - recent bugfix/refactor slices
   - imported-module hotspots
2. Improve semantic quality:
   - cleaner feature extraction
   - confidence scoring
   - optional user-curated subsystem mapping
3. Add export ergonomics:
   - file output path for query/export commands
   - maybe a dedicated `export` command
4. Add operational polish:
   - progress reporting during large ingests
   - chunked write reporting
   - incremental “ingest only new revisions” flow
5. Consider LSP enrichment as a separate pass for deeper symbol/reference resolution

## Resume Checklist

When resuming, verify these first:

1. `uv run pytest`
2. `uv run codekg doctor neo4j`
3. `uv run codekg schema init`
4. `uv run codekg repos`
5. Re-run one bounded ingest on a known repo before changing schema or semantics

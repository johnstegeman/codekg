from __future__ import annotations

from codekg.domain.graph import FileKind, FileTouchRecord
from codekg.domain.vcs import ChangedFileStatus
from codekg.semantic import extract_semantics


def test_extract_semantics_uses_summary_and_path_structure() -> None:
    semantic = extract_semantics(
        "feat: add haven.local.toml support",
        (
            FileTouchRecord(
                path="src/config/haven.rs",
                status=ChangedFileStatus.MODIFIED,
                kind=FileKind.SOURCE,
            ),
            FileTouchRecord(
                path="tests/integration.rs",
                status=ChangedFileStatus.MODIFIED,
                kind=FileKind.SOURCE,
            ),
        ),
    )

    assert semantic is not None
    assert semantic.change_intents == ("feature",)
    assert semantic.features == ("add haven.local.toml support",)
    assert semantic.subsystems == ("config", "integration")


def test_extract_semantics_marks_docs_only_and_ignores_readme_as_subsystem() -> None:
    semantic = extract_semantics(
        "docs: update README",
        (
            FileTouchRecord(
                path="README.md",
                status=ChangedFileStatus.MODIFIED,
                kind=FileKind.OTHER,
            ),
            FileTouchRecord(
                path="docs/reference/configuration.md",
                status=ChangedFileStatus.MODIFIED,
                kind=FileKind.OTHER,
            ),
        ),
    )

    assert semantic is not None
    assert "docs-only" in semantic.change_intents
    assert semantic.features == ()
    assert semantic.subsystems == ("reference",)


def test_extract_semantics_marks_build_or_ci_from_paths() -> None:
    semantic = extract_semantics(
        "chore: update release pipeline",
        (
            FileTouchRecord(
                path=".github/workflows/release.yml",
                status=ChangedFileStatus.MODIFIED,
                kind=FileKind.OTHER,
            ),
            FileTouchRecord(
                path="Cargo.toml",
                status=ChangedFileStatus.MODIFIED,
                kind=FileKind.CONFIG,
            ),
        ),
    )

    assert semantic is not None
    assert "build-or-ci" in semantic.change_intents
    assert semantic.subsystems == ()

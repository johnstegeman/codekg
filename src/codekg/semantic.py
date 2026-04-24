from __future__ import annotations

import re
from pathlib import Path

from codekg.domain.graph import FileKind, FileTouchRecord
from codekg.domain.semantic import SemanticRecord

CHANGE_INTENT_PATTERNS = (
    ("feature", re.compile(r"\b(feat|feature|add|introduce|support)\b", re.IGNORECASE)),
    ("bugfix", re.compile(r"\b(fix|bug|regression|repair)\b", re.IGNORECASE)),
    ("refactor", re.compile(r"\b(refactor|cleanup|rename|extract|reorganize)\b", re.IGNORECASE)),
    ("migration", re.compile(r"\b(migrate|migration)\b", re.IGNORECASE)),
    ("performance", re.compile(r"\b(perf|performance|optimi[sz]e)\b", re.IGNORECASE)),
    ("docs-only", re.compile(r"\b(docs|readme|documentation)\b", re.IGNORECASE)),
    ("test-only", re.compile(r"\b(test|tests)\b", re.IGNORECASE)),
    ("build-or-ci", re.compile(r"\b(ci|build|workflow|cargo|xcodeproj)\b", re.IGNORECASE)),
)
FEATURE_PREFIXES = frozenset(
    {
        "feat",
        "feature",
        "fix",
        "refactor",
        "perf",
        "performance",
        "migration",
        "migrate",
    }
)
ROOT_SKIP_PARTS = frozenset(
    {
        "src",
        "sources",
        "source",
        "lib",
        "app",
        "apps",
        "crates",
        "pkg",
        "packages",
        "modules",
        "tests",
        "test",
        "docs",
        "doc",
        "examples",
        "example",
    }
)
NON_SUBSYSTEM_FILENAMES = frozenset(
    {
        "readme",
        "changelog",
        "license",
        "cargo",
        "package",
        "pyproject",
        "package-lock",
        "pnpm-lock",
        "yarn",
        "dockerfile",
        "makefile",
    }
)


def extract_semantics(summary: str, touched_files: tuple[FileTouchRecord, ...]) -> SemanticRecord | None:
    normalized_summary = summary.strip()
    change_intents = _extract_change_intents(normalized_summary, touched_files)
    features = _extract_features(normalized_summary)
    subsystems = _extract_subsystems(touched_files)
    if not change_intents and not features and not subsystems:
        return None
    return SemanticRecord(
        change_intents=change_intents,
        features=features,
        subsystems=subsystems,
    )


def _extract_change_intents(
    summary: str,
    touched_files: tuple[FileTouchRecord, ...],
) -> tuple[str, ...]:
    intents: list[str] = [
        name for name, pattern in CHANGE_INTENT_PATTERNS if pattern.search(summary)
    ]
    if _is_docs_only_change(touched_files) and "docs-only" not in intents:
        intents.append("docs-only")
    if _is_test_only_change(touched_files) and "test-only" not in intents:
        intents.append("test-only")
    if _is_build_or_ci_change(touched_files) and "build-or-ci" not in intents:
        intents.append("build-or-ci")
    return tuple(intents)


def _extract_features(summary: str) -> tuple[str, ...]:
    if ":" not in summary:
        return ()
    prefix, tail = summary.split(":", 1)
    normalized_prefix = prefix.strip().lower()
    if normalized_prefix not in FEATURE_PREFIXES:
        return ()
    feature = _normalize_feature_name(tail)
    if feature is None:
        return ()
    return (feature,)


def _normalize_feature_name(value: str) -> str | None:
    feature = re.sub(r"\s+", " ", value.strip().lower())
    if not feature or len(feature) < 3:
        return None
    return feature


def _extract_subsystems(touched_files: tuple[FileTouchRecord, ...]) -> tuple[str, ...]:
    subsystems: list[str] = []
    for file_touch in touched_files:
        subsystem = _subsystem_for_path(Path(file_touch.path), file_touch.kind)
        if subsystem and subsystem not in subsystems:
            subsystems.append(subsystem)
    return tuple(subsystems)


def _subsystem_for_path(path: Path, kind: FileKind) -> str | None:
    if _is_build_or_ci_path(path):
        return None
    parts = [part.lower() for part in path.parts if not part.startswith(".")]
    if not parts:
        return None
    for index, part in enumerate(parts):
        if part in ROOT_SKIP_PARTS:
            continue
        if index == len(parts) - 1:
            return _subsystem_from_leaf(path, kind)
        if not _looks_like_filename(part):
            return part
    return _subsystem_from_leaf(path, kind)


def _subsystem_from_leaf(path: Path, kind: FileKind) -> str | None:
    if kind == FileKind.CONFIG:
        parent = path.parent.name.lower()
        if parent and parent != ".":
            return parent
        return None
    stem = path.stem.lower()
    if stem in NON_SUBSYSTEM_FILENAMES:
        return None
    if path.suffix.lower() in {".md", ".rst", ".txt"}:
        return None
    if not stem or stem.startswith("."):
        return None
    return stem


def _looks_like_filename(value: str) -> bool:
    return "." in value


def _is_docs_only_change(touched_files: tuple[FileTouchRecord, ...]) -> bool:
    return bool(touched_files) and all(_is_docs_path(Path(file_touch.path)) for file_touch in touched_files)


def _is_test_only_change(touched_files: tuple[FileTouchRecord, ...]) -> bool:
    return bool(touched_files) and all(_is_test_path(Path(file_touch.path)) for file_touch in touched_files)


def _is_build_or_ci_change(touched_files: tuple[FileTouchRecord, ...]) -> bool:
    return bool(touched_files) and all(_is_build_or_ci_path(Path(file_touch.path)) for file_touch in touched_files)


def _is_docs_path(path: Path) -> bool:
    lowered_parts = {part.lower() for part in path.parts}
    return (
        "docs" in lowered_parts
        or path.suffix.lower() in {".md", ".rst", ".txt"}
        or path.name.lower().startswith("readme")
    )


def _is_test_path(path: Path) -> bool:
    lowered_parts = {part.lower() for part in path.parts}
    return "tests" in lowered_parts or "test" in lowered_parts


def _is_build_or_ci_path(path: Path) -> bool:
    normalized = path.as_posix().lower()
    return (
        ".github/workflows/" in normalized
        or normalized.endswith((
            "cargo.toml",
            "cargo.lock",
            "package.json",
            "package-lock.json",
            "pnpm-lock.yaml",
            "yarn.lock",
            "pyproject.toml",
            "package.swift",
        ))
        or normalized.startswith(".mise/")
        or normalized.startswith(".github/")
    )

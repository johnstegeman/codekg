from __future__ import annotations

from pathlib import Path

from codekg.domain.graph import FileKind
from codekg.domain.language import ParseableLanguage
from codekg.parsers.registry import default_parser_registry

CONFIG_EXTENSIONS = frozenset(
    {
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".conf",
        ".properties",
    }
)
CONFIG_FILENAMES = frozenset(
    {
        ".env",
        ".gitignore",
        ".editorconfig",
        "dockerfile",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "tsconfig.json",
        "pyproject.toml",
        "cargo.toml",
        "cargo.lock",
        "package.swift",
    }
)


def classify_file(path: Path) -> tuple[FileKind, ParseableLanguage | None]:
    registry = default_parser_registry()
    language = registry.detect_language(path)
    if language is not None:
        return FileKind.SOURCE, language
    normalized_name = path.name.lower()
    normalized_suffix = path.suffix.lower()
    if normalized_name in CONFIG_FILENAMES or normalized_name.startswith(".env"):
        return FileKind.CONFIG, None
    if normalized_suffix in CONFIG_EXTENSIONS:
        return FileKind.CONFIG, None
    return FileKind.OTHER, None

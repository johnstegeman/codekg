from __future__ import annotations

from pathlib import Path

from codekg.domain.graph import FileKind
from codekg.domain.language import ParseableLanguage
from codekg.parsers import classify_file, default_parser_registry


def test_default_parser_registry_supports_requested_languages() -> None:
    registry = default_parser_registry()

    assert registry.supported_languages == (
        ParseableLanguage.CYPHER,
        ParseableLanguage.TYPESCRIPT,
        ParseableLanguage.JAVASCRIPT,
        ParseableLanguage.PYTHON,
        ParseableLanguage.SWIFT,
        ParseableLanguage.RUST,
    )


def test_default_parser_registry_detects_languages() -> None:
    registry = default_parser_registry()

    assert registry.detect_language(Path("query.cypher")) == ParseableLanguage.CYPHER
    assert registry.detect_language(Path("schema.cql")) == ParseableLanguage.CYPHER
    assert registry.detect_language(Path("main.ts")) == ParseableLanguage.TYPESCRIPT
    assert registry.detect_language(Path("view.tsx")) == ParseableLanguage.TYPESCRIPT
    assert registry.detect_language(Path("main.js")) == ParseableLanguage.JAVASCRIPT
    assert registry.detect_language(Path("component.jsx")) == ParseableLanguage.JAVASCRIPT
    assert registry.detect_language(Path("loader.mjs")) == ParseableLanguage.JAVASCRIPT
    assert registry.detect_language(Path("config.cjs")) == ParseableLanguage.JAVASCRIPT
    assert registry.detect_language(Path("app.py")) == ParseableLanguage.PYTHON
    assert registry.detect_language(Path("App.swift")) == ParseableLanguage.SWIFT
    assert registry.detect_language(Path("lib.rs")) == ParseableLanguage.RUST


def test_default_parser_registry_rejects_unknown_language() -> None:
    registry = default_parser_registry()

    assert registry.detect_language(Path("README.md")) is None
    assert registry.is_parseable(Path("README.md")) is False
    assert registry.is_parseable(Path("main.py")) is True


def test_classify_file_marks_config_and_source_files() -> None:
    assert classify_file(Path(".env")) == (FileKind.CONFIG, None)
    assert classify_file(Path("pyproject.toml")) == (FileKind.CONFIG, None)
    assert classify_file(Path("src/app.py")) == (
        FileKind.SOURCE,
        ParseableLanguage.PYTHON,
    )
    assert classify_file(Path("notes.txt")) == (FileKind.OTHER, None)

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from codekg.domain.language import ParseableLanguage


@dataclass(frozen=True)
class LanguageMatcher:
    language: ParseableLanguage
    extensions: frozenset[str]
    filenames: frozenset[str] = frozenset()

    def matches(self, path: Path) -> bool:
        normalized_name = path.name.lower()
        normalized_suffix = path.suffix.lower()
        return normalized_name in self.filenames or normalized_suffix in self.extensions


class ParserRegistry:
    def __init__(self, matchers: tuple[LanguageMatcher, ...]) -> None:
        self._matchers = matchers

    @property
    def supported_languages(self) -> tuple[ParseableLanguage, ...]:
        return tuple(matcher.language for matcher in self._matchers)

    def detect_language(self, path: Path) -> ParseableLanguage | None:
        for matcher in self._matchers:
            if matcher.matches(path):
                return matcher.language
        return None

    def is_parseable(self, path: Path) -> bool:
        return self.detect_language(path) is not None


def default_parser_registry() -> ParserRegistry:
    return ParserRegistry(
        (
            LanguageMatcher(
                language=ParseableLanguage.CYPHER,
                extensions=frozenset({".cypher", ".cql"}),
            ),
            LanguageMatcher(
                language=ParseableLanguage.TYPESCRIPT,
                extensions=frozenset({".ts", ".tsx"}),
            ),
            LanguageMatcher(
                language=ParseableLanguage.JAVASCRIPT,
                extensions=frozenset({".js", ".jsx", ".mjs", ".cjs"}),
            ),
            LanguageMatcher(
                language=ParseableLanguage.PYTHON,
                extensions=frozenset({".py"}),
            ),
            LanguageMatcher(
                language=ParseableLanguage.SWIFT,
                extensions=frozenset({".swift"}),
            ),
            LanguageMatcher(
                language=ParseableLanguage.RUST,
                extensions=frozenset({".rs"}),
            ),
        )
    )

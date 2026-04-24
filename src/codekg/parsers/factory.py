from __future__ import annotations

from codekg.domain.language import ParseableLanguage
from codekg.parsers.base import Parser
from codekg.parsers.cypher_parser import CypherParser
from codekg.parsers.javascript_like_parser import JavaScriptLikeParser
from codekg.parsers.python_parser import PythonParser
from codekg.parsers.rust_parser import RustParser
from codekg.parsers.swift_parser import SwiftParser


def build_parser(language: ParseableLanguage) -> Parser | None:
    if language == ParseableLanguage.CYPHER:
        return CypherParser()
    if language == ParseableLanguage.TYPESCRIPT:
        return JavaScriptLikeParser(ParseableLanguage.TYPESCRIPT)
    if language == ParseableLanguage.JAVASCRIPT:
        return JavaScriptLikeParser(ParseableLanguage.JAVASCRIPT)
    if language == ParseableLanguage.PYTHON:
        return PythonParser()
    if language == ParseableLanguage.SWIFT:
        return SwiftParser()
    if language == ParseableLanguage.RUST:
        return RustParser()
    return None

from __future__ import annotations

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import SymbolKind
from codekg.parsers.factory import build_parser
from codekg.parsers.swift_parser import SwiftParser


def test_build_parser_returns_swift_parser() -> None:
    parser = build_parser(ParseableLanguage.SWIFT)

    assert isinstance(parser, SwiftParser)


def test_swift_parser_extracts_symbols_and_imports() -> None:
    parser = SwiftParser()

    parsed = parser.parse(
        "Sources/App/Feature.swift",
        """
import Foundation
import SwiftUI

struct UserView {
    func render() -> String {
        return "ok"
    }
}

final class Greeter {
    func hello() -> String {
        return "hi"
    }
}

func bootstrap() {}
""".strip(),
    )

    assert parsed.language == ParseableLanguage.SWIFT
    assert [symbol.kind for symbol in parsed.symbols] == [
        SymbolKind.MODULE,
        SymbolKind.STRUCT,
        SymbolKind.METHOD,
        SymbolKind.CLASS,
        SymbolKind.METHOD,
        SymbolKind.FUNCTION,
    ]
    assert [symbol.qualified_name for symbol in parsed.symbols] == [
        "Sources.App.Feature",
        "Sources.App.Feature.UserView",
        "Sources.App.Feature.UserView.render",
        "Sources.App.Feature.Greeter",
        "Sources.App.Feature.Greeter.hello",
        "Sources.App.Feature.bootstrap",
    ]
    assert parsed.symbols[2].parent_symbol_id == parsed.symbols[1].id
    assert parsed.symbols[4].parent_symbol_id == parsed.symbols[3].id
    assert all(symbol.fingerprint for symbol in parsed.symbols)
    assert [item.imported_module for item in parsed.imports] == ["Foundation", "SwiftUI"]

from __future__ import annotations

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import SymbolKind
from codekg.parsers.factory import build_parser
from codekg.parsers.rust_parser import RustParser


def test_build_parser_returns_rust_parser() -> None:
    parser = build_parser(ParseableLanguage.RUST)

    assert isinstance(parser, RustParser)


def test_rust_parser_extracts_symbols_and_imports() -> None:
    parser = RustParser()

    parsed = parser.parse(
        "src/lib.rs",
        """
use std::collections::HashMap;

struct State {
    value: i32,
}

trait Renderable {
    fn render(&self) -> String;
}

impl State {
    fn new() -> Self {
        Self { value: 0 }
    }
}

fn bootstrap() {}
""".strip(),
    )

    assert parsed.language == ParseableLanguage.RUST
    assert [symbol.kind for symbol in parsed.symbols] == [
        SymbolKind.MODULE,
        SymbolKind.STRUCT,
        SymbolKind.TRAIT,
        SymbolKind.FUNCTION,
        SymbolKind.METHOD,
        SymbolKind.FUNCTION,
    ]
    assert [symbol.qualified_name for symbol in parsed.symbols] == [
        "src.lib",
        "src.lib.State",
        "src.lib.Renderable",
        "src.lib.Renderable.render",
        "src.lib.State.new",
        "src.lib.bootstrap",
    ]
    assert parsed.symbols[3].parent_symbol_id == parsed.symbols[2].id
    assert parsed.symbols[4].parent_symbol_id == parsed.symbols[1].id
    assert all(symbol.fingerprint for symbol in parsed.symbols)
    assert [item.imported_module for item in parsed.imports] == ["std::collections::HashMap"]

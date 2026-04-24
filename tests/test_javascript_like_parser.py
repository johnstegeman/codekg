from __future__ import annotations

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import SymbolKind
from codekg.parsers.factory import build_parser
from codekg.parsers.javascript_like_parser import JavaScriptLikeParser


def test_build_parser_returns_typescript_parser() -> None:
    parser = build_parser(ParseableLanguage.TYPESCRIPT)

    assert isinstance(parser, JavaScriptLikeParser)


def test_build_parser_returns_javascript_parser() -> None:
    parser = build_parser(ParseableLanguage.JAVASCRIPT)

    assert isinstance(parser, JavaScriptLikeParser)


def test_typescript_parser_extracts_symbols_and_imports() -> None:
    parser = JavaScriptLikeParser(ParseableLanguage.TYPESCRIPT)

    parsed = parser.parse(
        "src/app.ts",
        """
import { readFile } from "fs";
import "./polyfill";

export interface Greeter {
  hello(): string;
}

export class Service {
  async start(): Promise<void> {
    return;
  }
}

export async function bootstrap() {}
const helper = () => 1;
""".strip(),
    )

    assert parsed.language == ParseableLanguage.TYPESCRIPT
    assert [symbol.kind for symbol in parsed.symbols] == [
        SymbolKind.MODULE,
        SymbolKind.PROTOCOL,
        SymbolKind.CLASS,
        SymbolKind.METHOD,
        SymbolKind.FUNCTION,
        SymbolKind.FUNCTION,
    ]
    assert [symbol.qualified_name for symbol in parsed.symbols] == [
        "src.app",
        "src.app.Greeter",
        "src.app.Service",
        "src.app.Service.start",
        "src.app.bootstrap",
        "src.app.helper",
    ]
    assert parsed.symbols[3].parent_symbol_id == parsed.symbols[2].id
    assert [item.imported_module for item in parsed.imports] == ["fs", "./polyfill"]


def test_javascript_parser_extracts_symbols_and_imports() -> None:
    parser = JavaScriptLikeParser(ParseableLanguage.JAVASCRIPT)

    parsed = parser.parse(
        "src/main.js",
        """
const fs = require("fs");

class Runner {
  run() {
    return 1;
  }
}

function start() {
  return new Runner();
}
""".strip(),
    )

    assert parsed.language == ParseableLanguage.JAVASCRIPT
    assert [symbol.kind for symbol in parsed.symbols] == [
        SymbolKind.MODULE,
        SymbolKind.CLASS,
        SymbolKind.METHOD,
        SymbolKind.FUNCTION,
    ]
    assert [symbol.qualified_name for symbol in parsed.symbols] == [
        "src.main",
        "src.main.Runner",
        "src.main.Runner.run",
        "src.main.start",
    ]
    assert [item.imported_module for item in parsed.imports] == ["fs"]

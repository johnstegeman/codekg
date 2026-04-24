from __future__ import annotations

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import SymbolKind
from codekg.parsers.factory import build_parser
from codekg.parsers.python_parser import PythonParser


def test_build_parser_returns_python_parser() -> None:
    parser = build_parser(ParseableLanguage.PYTHON)

    assert isinstance(parser, PythonParser)


def test_python_parser_extracts_symbols_and_imports() -> None:
    parser = PythonParser()

    parsed = parser.parse(
        "src/codekg/example.py",
        """
import os
from pathlib import Path

def top_level():
    return os.getcwd()

class Greeter:
    def hello(self) -> str:
        return "hi"
""".strip(),
    )

    assert parsed.language == ParseableLanguage.PYTHON
    assert [symbol.kind for symbol in parsed.symbols] == [
        SymbolKind.MODULE,
        SymbolKind.FUNCTION,
        SymbolKind.CLASS,
        SymbolKind.METHOD,
    ]
    assert [symbol.qualified_name for symbol in parsed.symbols] == [
        "src.codekg.example",
        "src.codekg.example.top_level",
        "src.codekg.example.Greeter",
        "src.codekg.example.Greeter.hello",
    ]
    assert parsed.symbols[1].parent_symbol_id == parsed.symbols[0].id
    assert parsed.symbols[3].parent_symbol_id == parsed.symbols[2].id
    assert all(symbol.fingerprint for symbol in parsed.symbols)
    assert [(item.imported_module, item.imported_symbol) for item in parsed.imports] == [
        ("os", None),
        ("pathlib", "Path"),
    ]

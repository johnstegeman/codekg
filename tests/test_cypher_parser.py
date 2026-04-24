from __future__ import annotations

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import SymbolKind
from codekg.parsers.cypher_parser import CypherParser
from codekg.parsers.factory import build_parser


def test_build_parser_returns_cypher_parser() -> None:
    parser = build_parser(ParseableLanguage.CYPHER)

    assert isinstance(parser, CypherParser)


def test_cypher_parser_extracts_schema_symbols_and_procedure_calls() -> None:
    parser = CypherParser()

    parsed = parser.parse(
        "db/schema.cypher",
        """
CREATE INDEX person_name_index FOR (p:Person) ON (p.name);
CALL db.labels();
CALL db.index.fulltext.queryNodes("names", "alice");
""".strip(),
    )

    assert parsed.language == ParseableLanguage.CYPHER
    assert [symbol.kind for symbol in parsed.symbols] == [
        SymbolKind.MODULE,
        SymbolKind.FUNCTION,
        SymbolKind.FUNCTION,
        SymbolKind.FUNCTION,
    ]
    assert [symbol.qualified_name for symbol in parsed.symbols] == [
        "db.schema",
        "db.schema.person_name_index",
        "db.schema.db.labels",
        "db.schema.db.index.fulltext.queryNodes",
    ]
    assert [item.imported_module for item in parsed.imports] == [
        "db.labels",
        "db.index.fulltext.queryNodes",
    ]

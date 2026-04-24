from __future__ import annotations

import hashlib
import re
from pathlib import Path

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import ImportRecord, ParsedFileRecord, SymbolKind, SymbolRecord
from codekg.parsers.base import Parser

CALL_RE = re.compile(r"\bCALL\s+([A-Za-z_][A-Za-z0-9_.]*)", re.IGNORECASE)
SCHEMA_RE = re.compile(
    r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:RANGE\s+|TEXT\s+|POINT\s+|LOOKUP\s+)?(?:INDEX|CONSTRAINT)\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)


class CypherParser(Parser):
    def parse(self, path: str, source: str) -> ParsedFileRecord:
        lines = source.splitlines()
        module_qualified_name = _module_qualified_name(path)
        module_id = _symbol_id(path, SymbolKind.MODULE, module_qualified_name)
        symbols: list[SymbolRecord] = [
            SymbolRecord(
                id=module_id,
                path=path,
                language=ParseableLanguage.CYPHER,
                kind=SymbolKind.MODULE,
                name=Path(path).stem,
                qualified_name=module_qualified_name,
                fingerprint=_fingerprint_text(source),
                start_line=1,
                end_line=len(lines) or 1,
            )
        ]
        imports: list[ImportRecord] = []

        for index, line in enumerate(lines, start=1):
            schema_match = SCHEMA_RE.search(line)
            if schema_match:
                name = schema_match.group(1)
                qualified_name = f"{module_qualified_name}.{name}"
                symbols.append(
                    SymbolRecord(
                        id=_symbol_id(path, SymbolKind.FUNCTION, qualified_name),
                        path=path,
                        language=ParseableLanguage.CYPHER,
                        kind=SymbolKind.FUNCTION,
                        name=name,
                        qualified_name=qualified_name,
                        fingerprint=_fingerprint_text(line.strip()),
                        parent_symbol_id=module_id,
                        start_line=index,
                        end_line=index,
                    )
                )

            for procedure in CALL_RE.findall(line):
                qualified_name = f"{module_qualified_name}.{procedure}"
                symbols.append(
                    SymbolRecord(
                        id=_symbol_id(path, SymbolKind.FUNCTION, qualified_name),
                        path=path,
                        language=ParseableLanguage.CYPHER,
                        kind=SymbolKind.FUNCTION,
                        name=procedure.rsplit(".", 1)[-1],
                        qualified_name=qualified_name,
                        fingerprint=_fingerprint_text(line.strip()),
                        parent_symbol_id=module_id,
                        start_line=index,
                        end_line=index,
                    )
                )
                imports.append(
                    ImportRecord(
                        importer_path=path,
                        imported_module=procedure,
                        imported_symbol=None,
                        language=ParseableLanguage.CYPHER,
                        is_from_import=False,
                    )
                )

        deduped_symbols = _dedupe_symbols(symbols)
        deduped_imports = _dedupe_imports(imports)
        return ParsedFileRecord(
            path=path,
            language=ParseableLanguage.CYPHER,
            symbols=tuple(deduped_symbols),
            imports=tuple(deduped_imports),
        )


def _module_qualified_name(path: str) -> str:
    normalized = path.replace("\\", "/")
    suffix = Path(normalized).suffix
    if suffix:
        normalized = normalized[: -len(suffix)]
    return normalized.replace("/", ".")


def _symbol_id(path: str, kind: SymbolKind, qualified_name: str) -> str:
    return f"cypher:{path}:{kind.value}:{qualified_name}"


def _dedupe_symbols(symbols: list[SymbolRecord]) -> list[SymbolRecord]:
    deduped: list[SymbolRecord] = []
    seen: set[str] = set()
    for symbol in symbols:
        if symbol.id not in seen:
            seen.add(symbol.id)
            deduped.append(symbol)
    return deduped


def _dedupe_imports(imports: list[ImportRecord]) -> list[ImportRecord]:
    deduped: list[ImportRecord] = []
    seen: set[str] = set()
    for import_record in imports:
        if import_record.imported_module not in seen:
            seen.add(import_record.imported_module)
            deduped.append(import_record)
    return deduped


def _fingerprint_text(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()

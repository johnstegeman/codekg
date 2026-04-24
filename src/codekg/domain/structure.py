from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from codekg.domain.language import ParseableLanguage


class SymbolKind(StrEnum):
    MODULE = "module"
    CLASS = "class"
    STRUCT = "struct"
    ENUM = "enum"
    TRAIT = "trait"
    PROTOCOL = "protocol"
    ACTOR = "actor"
    FUNCTION = "function"
    METHOD = "method"


@dataclass(frozen=True)
class SymbolRecord:
    id: str
    path: str
    language: ParseableLanguage
    kind: SymbolKind
    name: str
    qualified_name: str
    fingerprint: str
    parent_symbol_id: str | None = None
    start_line: int | None = None
    end_line: int | None = None


class SymbolDeltaKind(StrEnum):
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"


@dataclass(frozen=True)
class SymbolDeltaRecord:
    symbol: SymbolRecord
    kind: SymbolDeltaKind


@dataclass(frozen=True)
class ImportRecord:
    importer_path: str
    imported_module: str
    language: ParseableLanguage
    imported_symbol: str | None = None
    is_from_import: bool = False


@dataclass(frozen=True)
class ParsedFileRecord:
    path: str
    language: ParseableLanguage
    symbols: tuple[SymbolRecord, ...]
    imports: tuple[ImportRecord, ...]

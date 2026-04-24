from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import ImportRecord, ParsedFileRecord, SymbolKind, SymbolRecord
from codekg.parsers.base import Parser

IMPORT_RE = re.compile(r"^\s*import\s+(.+?)\s*$")
TYPE_RE = re.compile(r"\b(class|struct|enum|protocol|actor)\s+([A-Za-z_][A-Za-z0-9_]*)")
FUNC_RE = re.compile(r"\bfunc\s+([A-Za-z_][A-Za-z0-9_]*)")


@dataclass
class TypeContext:
    symbol_id: str
    qualified_name: str
    depth: int


class SwiftParser(Parser):
    def parse(self, path: str, source: str) -> ParsedFileRecord:
        lines = source.splitlines()
        module_qualified_name = _module_qualified_name(path)
        module_id = _symbol_id(path, SymbolKind.MODULE, module_qualified_name)
        symbols: list[SymbolRecord] = [
            SymbolRecord(
                id=module_id,
                path=path,
                language=ParseableLanguage.SWIFT,
                kind=SymbolKind.MODULE,
                name=Path(path).stem,
                qualified_name=module_qualified_name,
                fingerprint=_fingerprint_text(source),
                start_line=1,
                end_line=len(lines) or 1,
            )
        ]
        imports: list[ImportRecord] = []
        brace_depth = 0
        type_stack: list[TypeContext] = []

        for index, raw_line in enumerate(lines, start=1):
            line = _strip_line_comment(raw_line)
            if not line.strip():
                brace_depth += line.count("{") - line.count("}")
                type_stack = [item for item in type_stack if brace_depth >= item.depth]
                continue

            import_match = IMPORT_RE.match(line)
            if import_match:
                imports.append(
                    ImportRecord(
                        importer_path=path,
                        imported_module=import_match.group(1).strip(),
                        imported_symbol=None,
                        language=ParseableLanguage.SWIFT,
                        is_from_import=False,
                    )
                )

            type_match = TYPE_RE.search(line)
            pending_type: tuple[SymbolRecord, int] | None = None
            if type_match:
                kind = _type_kind(type_match.group(1))
                name = type_match.group(2)
                parent = type_stack[-1] if type_stack else None
                qualified_name = (
                    f"{parent.qualified_name}.{name}" if parent else f"{module_qualified_name}.{name}"
                )
                block_end = _find_block_end(lines, index - 1)
                type_symbol = SymbolRecord(
                    id=_symbol_id(path, kind, qualified_name),
                    path=path,
                    language=ParseableLanguage.SWIFT,
                    kind=kind,
                    name=name,
                    qualified_name=qualified_name,
                    fingerprint=_fingerprint_slice(lines, index, block_end),
                    parent_symbol_id=parent.symbol_id if parent else module_id,
                    start_line=index,
                    end_line=block_end,
                )
                symbols.append(type_symbol)
                pending_type = (type_symbol, brace_depth + line.count("{") - line.count("}"))

            func_match = FUNC_RE.search(line)
            if func_match:
                name = func_match.group(1)
                parent = type_stack[-1] if type_stack else None
                is_method = parent is not None
                qualified_name = (
                    f"{parent.qualified_name}.{name}" if parent else f"{module_qualified_name}.{name}"
                )
                block_end = _find_block_end(lines, index - 1)
                symbols.append(
                    SymbolRecord(
                        id=_symbol_id(
                            path,
                            SymbolKind.METHOD if is_method else SymbolKind.FUNCTION,
                            qualified_name,
                        ),
                        path=path,
                        language=ParseableLanguage.SWIFT,
                        kind=SymbolKind.METHOD if is_method else SymbolKind.FUNCTION,
                        name=name,
                        qualified_name=qualified_name,
                        fingerprint=_fingerprint_slice(lines, index, block_end),
                        parent_symbol_id=parent.symbol_id if parent else module_id,
                        start_line=index,
                        end_line=block_end,
                    )
                )

            brace_depth += line.count("{") - line.count("}")
            if pending_type is not None and "{" in line:
                type_stack.append(
                    TypeContext(
                        symbol_id=pending_type[0].id,
                        qualified_name=pending_type[0].qualified_name,
                        depth=max(pending_type[1], 1),
                    )
                )
            type_stack = [item for item in type_stack if brace_depth >= item.depth]

        return ParsedFileRecord(
            path=path,
            language=ParseableLanguage.SWIFT,
            symbols=tuple(symbols),
            imports=tuple(imports),
        )


def _module_qualified_name(path: str) -> str:
    normalized = path.replace("\\", "/")
    if normalized.endswith(".swift"):
        normalized = normalized[:-6]
    return normalized.replace("/", ".")


def _symbol_id(path: str, kind: SymbolKind, qualified_name: str) -> str:
    return f"swift:{path}:{kind.value}:{qualified_name}"


def _type_kind(name: str) -> SymbolKind:
    return {
        "class": SymbolKind.CLASS,
        "struct": SymbolKind.STRUCT,
        "enum": SymbolKind.ENUM,
        "protocol": SymbolKind.PROTOCOL,
        "actor": SymbolKind.ACTOR,
    }[name]


def _strip_line_comment(line: str) -> str:
    if "//" not in line:
        return line
    return line.split("//", 1)[0]


def _find_block_end(lines: list[str], start_index: int) -> int:
    depth = 0
    saw_open = False
    for index in range(start_index, len(lines)):
        line = _strip_line_comment(lines[index])
        depth += line.count("{")
        if line.count("{"):
            saw_open = True
        depth -= line.count("}")
        if saw_open and depth <= 0:
            return index + 1
    return start_index + 1


def _fingerprint_slice(lines: list[str], start_line: int, end_line: int) -> str:
    return _fingerprint_text("\n".join(lines[start_line - 1 : end_line]))


def _fingerprint_text(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()

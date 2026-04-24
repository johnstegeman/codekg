from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import ImportRecord, ParsedFileRecord, SymbolKind, SymbolRecord
from codekg.parsers.base import Parser

USE_RE = re.compile(r"^\s*use\s+(.+?);")
TYPE_RE = re.compile(r"\b(struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)")
FN_RE = re.compile(r"\bfn\s+([A-Za-z_][A-Za-z0-9_]*)")
IMPL_RE = re.compile(r"\bimpl(?:<[^>]+>)?(?:\s+[^{}]+?\s+for)?\s+([A-Za-z_][A-Za-z0-9_]*)")


@dataclass
class ImplContext:
    target_name: str
    symbol_id: str | None
    qualified_name: str
    depth: int


@dataclass
class TypeContext:
    symbol_id: str
    qualified_name: str
    depth: int


class RustParser(Parser):
    def parse(self, path: str, source: str) -> ParsedFileRecord:
        lines = source.splitlines()
        module_qualified_name = _module_qualified_name(path)
        module_id = _symbol_id(path, SymbolKind.MODULE, module_qualified_name)
        symbols: list[SymbolRecord] = [
            SymbolRecord(
                id=module_id,
                path=path,
                language=ParseableLanguage.RUST,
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
        impl_stack: list[ImplContext] = []
        type_stack: list[TypeContext] = []
        type_symbols_by_name: dict[str, SymbolRecord] = {}

        for index, raw_line in enumerate(lines, start=1):
            line = _strip_line_comment(raw_line)
            if not line.strip():
                brace_depth += line.count("{") - line.count("}")
                impl_stack = [item for item in impl_stack if brace_depth >= item.depth]
                type_stack = [item for item in type_stack if brace_depth >= item.depth]
                continue

            use_match = USE_RE.match(line)
            if use_match:
                imports.append(
                    ImportRecord(
                        importer_path=path,
                        imported_module=use_match.group(1).strip(),
                        imported_symbol=None,
                        language=ParseableLanguage.RUST,
                        is_from_import=False,
                    )
                )

            type_match = TYPE_RE.search(line)
            pending_type: SymbolRecord | None = None
            if type_match:
                kind = _type_kind(type_match.group(1))
                name = type_match.group(2)
                qualified_name = f"{module_qualified_name}.{name}"
                block_end = _find_block_end(lines, index - 1)
                symbol = SymbolRecord(
                    id=_symbol_id(path, kind, qualified_name),
                    path=path,
                    language=ParseableLanguage.RUST,
                    kind=kind,
                    name=name,
                    qualified_name=qualified_name,
                    fingerprint=_fingerprint_slice(lines, index, block_end),
                    parent_symbol_id=module_id,
                    start_line=index,
                    end_line=block_end,
                )
                type_symbols_by_name[name] = symbol
                symbols.append(symbol)
                pending_type = symbol

            impl_match = IMPL_RE.search(line)
            if impl_match and "{" in line:
                target_name = impl_match.group(1)
                parent_symbol = type_symbols_by_name.get(target_name)
                impl_stack.append(
                    ImplContext(
                        target_name=target_name,
                        symbol_id=parent_symbol.id if parent_symbol else None,
                        qualified_name=(
                            parent_symbol.qualified_name
                            if parent_symbol
                            else f"{module_qualified_name}.{target_name}"
                        ),
                        depth=max(brace_depth + line.count("{") - line.count("}"), 1),
                    )
                )

            fn_match = FN_RE.search(line)
            if fn_match:
                name = fn_match.group(1)
                impl_context = impl_stack[-1] if impl_stack else None
                type_context = type_stack[-1] if type_stack else None
                parent_context = impl_context or type_context
                is_method = impl_context is not None
                qualified_name = (
                    f"{parent_context.qualified_name}.{name}"
                    if parent_context
                    else f"{module_qualified_name}.{name}"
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
                        language=ParseableLanguage.RUST,
                        kind=SymbolKind.METHOD if is_method else SymbolKind.FUNCTION,
                        name=name,
                        qualified_name=qualified_name,
                        fingerprint=_fingerprint_slice(lines, index, block_end),
                        parent_symbol_id=parent_context.symbol_id if parent_context else module_id,
                        start_line=index,
                        end_line=block_end,
                    )
                )

            brace_depth += line.count("{") - line.count("}")
            if pending_type is not None and "{" in line:
                type_stack.append(
                    TypeContext(
                        symbol_id=pending_type.id,
                        qualified_name=pending_type.qualified_name,
                        depth=max(brace_depth, 1),
                    )
                )
            impl_stack = [item for item in impl_stack if brace_depth >= item.depth]
            type_stack = [item for item in type_stack if brace_depth >= item.depth]

        return ParsedFileRecord(
            path=path,
            language=ParseableLanguage.RUST,
            symbols=tuple(symbols),
            imports=tuple(imports),
        )


def _module_qualified_name(path: str) -> str:
    normalized = path.replace("\\", "/")
    if normalized.endswith(".rs"):
        normalized = normalized[:-3]
    return normalized.replace("/", ".")


def _symbol_id(path: str, kind: SymbolKind, qualified_name: str) -> str:
    return f"rust:{path}:{kind.value}:{qualified_name}"


def _type_kind(name: str) -> SymbolKind:
    return {
        "struct": SymbolKind.STRUCT,
        "enum": SymbolKind.ENUM,
        "trait": SymbolKind.TRAIT,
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

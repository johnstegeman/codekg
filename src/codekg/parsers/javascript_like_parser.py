from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import ImportRecord, ParsedFileRecord, SymbolKind, SymbolRecord
from codekg.parsers.base import Parser

IMPORT_FROM_RE = re.compile(r"""^\s*import\s+.+?\s+from\s+['"]([^'"]+)['"]""")
IMPORT_SIDE_EFFECT_RE = re.compile(r"""^\s*import\s+['"]([^'"]+)['"]""")
EXPORT_FROM_RE = re.compile(r"""^\s*export\s+.+?\s+from\s+['"]([^'"]+)['"]""")
REQUIRE_RE = re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)""")
CLASS_RE = re.compile(r"\bclass\s+([A-Za-z_$][A-Za-z0-9_$]*)")
INTERFACE_RE = re.compile(r"\binterface\s+([A-Za-z_$][A-Za-z0-9_$]*)")
FUNCTION_RE = re.compile(
    r"\b(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)"
)
CONST_FUNCTION_RE = re.compile(
    r"\b(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*=>"
)
METHOD_RE = re.compile(
    r"^\s*(?:async\s+)?([A-Za-z_$][A-Za-z0-9_$]*)\s*\([^;)]*\)\s*(?::\s*[^{]+)?\{"
)


@dataclass
class TypeContext:
    symbol_id: str
    qualified_name: str
    depth: int


class JavaScriptLikeParser(Parser):
    def __init__(self, language: ParseableLanguage) -> None:
        self.language = language

    def parse(self, path: str, source: str) -> ParsedFileRecord:
        lines = source.splitlines()
        module_qualified_name = _module_qualified_name(path)
        module_id = _symbol_id(self.language, path, SymbolKind.MODULE, module_qualified_name)
        symbols: list[SymbolRecord] = [
            SymbolRecord(
                id=module_id,
                path=path,
                language=self.language,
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

            imports.extend(_imports_for_line(path, self.language, line))

            interface_match = INTERFACE_RE.search(line) if self.language == ParseableLanguage.TYPESCRIPT else None
            class_match = CLASS_RE.search(line)
            pending_type: tuple[SymbolRecord, int] | None = None
            if interface_match:
                pending_type = _type_symbol(
                    language=self.language,
                    path=path,
                    module_qualified_name=module_qualified_name,
                    module_id=module_id,
                    type_stack=type_stack,
                    name=interface_match.group(1),
                    kind=SymbolKind.PROTOCOL,
                    lines=lines,
                    line_number=index,
                )
                symbols.append(pending_type[0])
            elif class_match:
                pending_type = _type_symbol(
                    language=self.language,
                    path=path,
                    module_qualified_name=module_qualified_name,
                    module_id=module_id,
                    type_stack=type_stack,
                    name=class_match.group(1),
                    kind=SymbolKind.CLASS,
                    lines=lines,
                    line_number=index,
                )
                symbols.append(pending_type[0])

            function_match = FUNCTION_RE.search(line) or CONST_FUNCTION_RE.search(line)
            if function_match:
                name = function_match.group(1)
                parent = type_stack[-1] if type_stack else None
                kind = SymbolKind.METHOD if parent else SymbolKind.FUNCTION
                qualified_name = (
                    f"{parent.qualified_name}.{name}" if parent else f"{module_qualified_name}.{name}"
                )
                block_end = _find_block_end(lines, index - 1)
                symbols.append(
                    SymbolRecord(
                        id=_symbol_id(self.language, path, kind, qualified_name),
                        path=path,
                        language=self.language,
                        kind=kind,
                        name=name,
                        qualified_name=qualified_name,
                        fingerprint=_fingerprint_slice(lines, index, block_end),
                        parent_symbol_id=parent.symbol_id if parent else module_id,
                        start_line=index,
                        end_line=block_end,
                    )
                )
            elif type_stack:
                method_match = METHOD_RE.match(line)
                if method_match and method_match.group(1) != "constructor":
                    name = method_match.group(1)
                    parent = type_stack[-1]
                    qualified_name = f"{parent.qualified_name}.{name}"
                    block_end = _find_block_end(lines, index - 1)
                    symbols.append(
                        SymbolRecord(
                            id=_symbol_id(self.language, path, SymbolKind.METHOD, qualified_name),
                            path=path,
                            language=self.language,
                            kind=SymbolKind.METHOD,
                            name=name,
                            qualified_name=qualified_name,
                            fingerprint=_fingerprint_slice(lines, index, block_end),
                            parent_symbol_id=parent.symbol_id,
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
                        depth=max(brace_depth, 1),
                    )
                )
            type_stack = [item for item in type_stack if brace_depth >= item.depth]

        return ParsedFileRecord(
            path=path,
            language=self.language,
            symbols=tuple(symbols),
            imports=tuple(imports),
        )


def _type_symbol(
    *,
    language: ParseableLanguage,
    path: str,
    module_qualified_name: str,
    module_id: str,
    type_stack: list[TypeContext],
    name: str,
    kind: SymbolKind,
    lines: list[str],
    line_number: int,
) -> tuple[SymbolRecord, int]:
    parent = type_stack[-1] if type_stack else None
    qualified_name = f"{parent.qualified_name}.{name}" if parent else f"{module_qualified_name}.{name}"
    block_end = _find_block_end(lines, line_number - 1)
    symbol = SymbolRecord(
        id=_symbol_id(language, path, kind, qualified_name),
        path=path,
        language=language,
        kind=kind,
        name=name,
        qualified_name=qualified_name,
        fingerprint=_fingerprint_slice(lines, line_number, block_end),
        parent_symbol_id=parent.symbol_id if parent else module_id,
        start_line=line_number,
        end_line=block_end,
    )
    return symbol, line_number


def _imports_for_line(path: str, language: ParseableLanguage, line: str) -> list[ImportRecord]:
    records: list[ImportRecord] = []
    import_from_match = IMPORT_FROM_RE.match(line)
    if import_from_match:
        records.append(
            ImportRecord(
                importer_path=path,
                imported_module=import_from_match.group(1),
                imported_symbol=None,
                language=language,
                is_from_import=True,
            )
        )
    side_effect_match = IMPORT_SIDE_EFFECT_RE.match(line)
    if side_effect_match:
        records.append(
            ImportRecord(
                importer_path=path,
                imported_module=side_effect_match.group(1),
                imported_symbol=None,
                language=language,
                is_from_import=False,
            )
        )
    export_from_match = EXPORT_FROM_RE.match(line)
    if export_from_match:
        records.append(
            ImportRecord(
                importer_path=path,
                imported_module=export_from_match.group(1),
                imported_symbol=None,
                language=language,
                is_from_import=True,
            )
        )
    require_match = REQUIRE_RE.search(line)
    if require_match:
        records.append(
            ImportRecord(
                importer_path=path,
                imported_module=require_match.group(1),
                imported_symbol=None,
                language=language,
                is_from_import=False,
            )
        )
    deduped: list[ImportRecord] = []
    seen: set[tuple[str, bool]] = set()
    for record in records:
        key = (record.imported_module, record.is_from_import)
        if key not in seen:
            seen.add(key)
            deduped.append(record)
    return deduped


def _module_qualified_name(path: str) -> str:
    normalized = path.replace("\\", "/")
    suffix = Path(normalized).suffix
    if suffix:
        normalized = normalized[: -len(suffix)]
    return normalized.replace("/", ".")


def _symbol_id(
    language: ParseableLanguage,
    path: str,
    kind: SymbolKind,
    qualified_name: str,
) -> str:
    return f"{language.value}:{path}:{kind.value}:{qualified_name}"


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

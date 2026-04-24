from __future__ import annotations

import ast
import hashlib
from pathlib import Path

from codekg.domain.language import ParseableLanguage
from codekg.domain.structure import (
    ImportRecord,
    ParsedFileRecord,
    SymbolKind,
    SymbolRecord,
)
from codekg.parsers.base import Parser


class PythonParser(Parser):
    def parse(self, path: str, source: str) -> ParsedFileRecord:
        tree = ast.parse(source, filename=path)
        module_qualified_name = _module_qualified_name(path)
        module_id = _symbol_id(path, SymbolKind.MODULE, module_qualified_name)
        symbols: list[SymbolRecord] = [
            SymbolRecord(
                id=module_id,
                path=path,
                language=ParseableLanguage.PYTHON,
                kind=SymbolKind.MODULE,
                name=Path(path).stem,
                qualified_name=module_qualified_name,
                fingerprint=_fingerprint(tree),
                start_line=1,
                end_line=len(source.splitlines()) or 1,
            )
        ]
        imports: list[ImportRecord] = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                imports.extend(_imports_from_import(path, node))
                continue
            if isinstance(node, ast.ImportFrom):
                imports.extend(_imports_from_import_from(path, node))
                continue
            if isinstance(node, ast.ClassDef):
                symbols.extend(_class_symbols(path, module_qualified_name, module_id, node))
                continue
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbols.append(
                    _function_symbol(
                        path=path,
                        qualified_name=f"{module_qualified_name}.{node.name}",
                        name=node.name,
                        kind=SymbolKind.FUNCTION,
                        parent_symbol_id=module_id,
                        node=node,
                    )
                )
        return ParsedFileRecord(
            path=path,
            language=ParseableLanguage.PYTHON,
            symbols=tuple(symbols),
            imports=tuple(imports),
        )


def _module_qualified_name(path: str) -> str:
    normalized = path.replace("\\", "/")
    if normalized.endswith("/__init__.py"):
        normalized = normalized[: -len("/__init__.py")]
    elif normalized.endswith(".py"):
        normalized = normalized[:-3]
    return normalized.replace("/", ".")


def _symbol_id(path: str, kind: SymbolKind, qualified_name: str) -> str:
    return f"python:{path}:{kind.value}:{qualified_name}"


def _function_symbol(
    *,
    path: str,
    qualified_name: str,
    name: str,
    kind: SymbolKind,
    parent_symbol_id: str,
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> SymbolRecord:
    return SymbolRecord(
        id=_symbol_id(path, kind, qualified_name),
        path=path,
        language=ParseableLanguage.PYTHON,
        kind=kind,
        name=name,
        qualified_name=qualified_name,
        fingerprint=_fingerprint(node),
        parent_symbol_id=parent_symbol_id,
        start_line=node.lineno,
        end_line=getattr(node, "end_lineno", node.lineno),
    )


def _class_symbols(
    path: str,
    module_qualified_name: str,
    module_id: str,
    node: ast.ClassDef,
) -> list[SymbolRecord]:
    class_qualified_name = f"{module_qualified_name}.{node.name}"
    class_symbol = SymbolRecord(
        id=_symbol_id(path, SymbolKind.CLASS, class_qualified_name),
        path=path,
        language=ParseableLanguage.PYTHON,
        kind=SymbolKind.CLASS,
        name=node.name,
        qualified_name=class_qualified_name,
        fingerprint=_fingerprint(node),
        parent_symbol_id=module_id,
        start_line=node.lineno,
        end_line=getattr(node, "end_lineno", node.lineno),
    )
    symbols = [class_symbol]
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(
                _function_symbol(
                    path=path,
                    qualified_name=f"{class_qualified_name}.{child.name}",
                    name=child.name,
                    kind=SymbolKind.METHOD,
                    parent_symbol_id=class_symbol.id,
                    node=child,
                )
            )
    return symbols


def _imports_from_import(path: str, node: ast.Import) -> list[ImportRecord]:
    records: list[ImportRecord] = []
    for alias in node.names:
        records.append(
            ImportRecord(
                importer_path=path,
                imported_module=alias.name,
                imported_symbol=None,
                language=ParseableLanguage.PYTHON,
                is_from_import=False,
            )
        )
    return records


def _imports_from_import_from(path: str, node: ast.ImportFrom) -> list[ImportRecord]:
    module_name = ("." * node.level) + (node.module or "")
    return [
        ImportRecord(
            importer_path=path,
            imported_module=module_name,
            imported_symbol=alias.name,
            language=ParseableLanguage.PYTHON,
            is_from_import=True,
        )
        for alias in node.names
    ]


def _fingerprint(node: ast.AST) -> str:
    dumped = ast.dump(node, annotate_fields=True, include_attributes=False)
    return hashlib.sha1(dumped.encode("utf-8")).hexdigest()

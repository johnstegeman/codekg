from __future__ import annotations

from codekg.domain.structure import ParsedFileRecord, SymbolDeltaKind, SymbolDeltaRecord


def diff_parsed_files(
    current: ParsedFileRecord | None,
    previous: ParsedFileRecord | None,
) -> tuple[SymbolDeltaRecord, ...]:
    current_symbols = {symbol.id: symbol for symbol in current.symbols} if current else {}
    previous_symbols = {symbol.id: symbol for symbol in previous.symbols} if previous else {}

    deltas: list[SymbolDeltaRecord] = []
    for symbol_id in sorted(current_symbols.keys() - previous_symbols.keys()):
        deltas.append(SymbolDeltaRecord(symbol=current_symbols[symbol_id], kind=SymbolDeltaKind.ADDED))
    for symbol_id in sorted(previous_symbols.keys() - current_symbols.keys()):
        deltas.append(
            SymbolDeltaRecord(symbol=previous_symbols[symbol_id], kind=SymbolDeltaKind.REMOVED)
        )
    for symbol_id in sorted(current_symbols.keys() & previous_symbols.keys()):
        current_symbol = current_symbols[symbol_id]
        previous_symbol = previous_symbols[symbol_id]
        if current_symbol.fingerprint != previous_symbol.fingerprint:
            deltas.append(SymbolDeltaRecord(symbol=current_symbol, kind=SymbolDeltaKind.MODIFIED))
    return tuple(deltas)

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SemanticRecord:
    change_intents: tuple[str, ...]
    features: tuple[str, ...]
    subsystems: tuple[str, ...]

from __future__ import annotations

from abc import ABC, abstractmethod

from codekg.domain.structure import ParsedFileRecord


class Parser(ABC):
    @abstractmethod
    def parse(self, path: str, source: str) -> ParsedFileRecord:
        raise NotImplementedError

from dataclasses import dataclass
from typing import Any

from pydantic import TypeAdapter


@dataclass(frozen=True)
class Definition:
    key: str
    type: Any
    default: Any
    scopes: tuple[str, ...]
    permission: str

    @property
    def adapter(self) -> TypeAdapter:
        return TypeAdapter(self.type)


DEFINITIONS: dict[str, Definition] = {}


def define(key: str, type, default, scopes: list[str], permission: str = "settings.edit") -> None:
    DEFINITIONS[key] = Definition(key, type, default, tuple(scopes), permission)

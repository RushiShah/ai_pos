from dataclasses import dataclass
from collections.abc import Callable
from typing import Any

from pydantic import TypeAdapter


@dataclass(frozen=True)
class Definition:
    key: str
    type: Any
    default: Any
    scopes: tuple[str, ...]
    permission: str
    check: Callable | None = None

    @property
    def adapter(self) -> TypeAdapter:
        return TypeAdapter(self.type)


DEFINITIONS: dict[str, Definition] = {}


def define(key: str, type, default, scopes: list[str], permission: str = "settings.edit",
           check: Callable | None = None) -> None:
    """`check(db, ctx, value)` raises AppError for values that are well-typed but not allowed."""
    DEFINITIONS[key] = Definition(key, type, default, tuple(scopes), permission, check)

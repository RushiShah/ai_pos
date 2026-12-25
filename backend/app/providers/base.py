"""Interfaces for outside services. Real adapters are added when the client supplies accounts."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SendResult:
    id: str
    simulated: bool


class EmailProvider(Protocol):
    def send(self, to: str, subject: str, body: str) -> SendResult: ...


class SmsProvider(Protocol):
    def send(self, to: str, body: str) -> SendResult: ...


class PushProvider(Protocol):
    def send(self, to: str, body: str) -> SendResult: ...

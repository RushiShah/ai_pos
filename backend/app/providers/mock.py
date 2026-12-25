from app.core.db import session_scope
from app.core.ids import new_id
from app.providers.base import SendResult
from app.providers.models import MockMessage


def _keep(channel: str, to: str, subject: str | None, body: str) -> SendResult:
    message_id = new_id()
    with session_scope() as db:
        db.add(MockMessage(id=message_id, channel=channel, recipient=to, subject=subject, body=body))
    return SendResult(str(message_id), simulated=True)


class MockEmail:
    def send(self, to: str, subject: str, body: str) -> SendResult:
        return _keep("email", to, subject, body)


class MockSms:
    def send(self, to: str, body: str) -> SendResult:
        return _keep("sms", to, None, body)


class MockPush:
    def send(self, to: str, body: str) -> SendResult:
        return _keep("push", to, None, body)

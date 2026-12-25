from app.core.config import Settings
from app.providers.base import EmailProvider, SmsProvider
from app.providers.mock import MockEmail, MockPush, MockSms


def check(settings: Settings) -> None:
    """A live system must never take or tax money through a simulation."""
    if settings.production:
        for name in ("payment_provider", "tax_provider"):
            if getattr(settings, name) == "mock":
                raise RuntimeError(f"{name.upper()} is simulated; set a real provider before running in production")


def email() -> EmailProvider:
    return MockEmail()


def sms() -> SmsProvider:
    return MockSms()


def push():
    return MockPush()

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    owner_database_url: str
    redis_url: str
    payment_provider: str
    tax_provider: str
    sso_mock: bool

    @property
    def production(self) -> bool:
        return self.app_env == "production"


def load() -> Settings:
    env = os.environ.get
    return Settings(
        app_env=env("APP_ENV", "production"),
        database_url=env("DATABASE_URL", "postgresql+psycopg://pos_app:pos_app_dev@127.0.0.1:5439/pos"),
        owner_database_url=env("OWNER_DATABASE_URL", "postgresql+psycopg://pos_owner:pos_owner_dev@127.0.0.1:5439/pos"),
        redis_url=env("REDIS_URL", "redis://127.0.0.1:6380/0"),
        payment_provider=env("PAYMENT_PROVIDER", "mock"),
        tax_provider=env("TAX_PROVIDER", "mock"),
        sso_mock=env("SSO_MOCK") == "1",
    )


settings = load()

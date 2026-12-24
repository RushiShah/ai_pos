from dataclasses import replace

import pytest

from app.core.config import settings
from app.providers import registry


@pytest.mark.parametrize("field", ["payment_provider", "tax_provider"])
def test_production_refuses_simulated_money_providers(field):
    live = replace(settings, app_env="production", payment_provider="live", tax_provider="live")
    registry.check(live)
    with pytest.raises(RuntimeError, match="simulated"):
        registry.check(replace(live, **{field: "mock"}))


def test_outbox_is_hidden_in_production(client, monkeypatch):
    from app.providers import router

    monkeypatch.setattr(router, "settings", replace(settings, app_env="production"))
    assert client.get("/api/v1/dev/outbox").status_code == 404

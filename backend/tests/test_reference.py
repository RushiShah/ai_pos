def test_reference_lists_are_public(client):
    data = client.get("/api/v1/reference").json()
    assert {"KE", "IN", "US", "BR"} <= set(data["countries"])
    assert {"KES", "JPY", "KWD"} <= set(data["currencies"])
    assert "Africa/Nairobi" in data["timezones"]


def test_reference_says_whether_simulated_sso_is_on(client, monkeypatch):
    from dataclasses import replace

    from app.auth import sso
    from app.core.config import settings

    assert client.get("/api/v1/reference").json()["sso_simulated"] is False
    monkeypatch.setattr(sso, "settings", replace(settings, sso_mock=True))
    assert client.get("/api/v1/reference").json()["sso_simulated"] is True

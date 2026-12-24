def test_reference_lists_are_public(client):
    data = client.get("/api/v1/reference").json()
    assert {"KE", "IN", "US", "BR"} <= set(data["countries"])
    assert {"KES", "JPY", "KWD"} <= set(data["currencies"])
    assert "Africa/Nairobi" in data["timezones"]

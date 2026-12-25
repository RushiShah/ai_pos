"""How an address is written, country by country."""

PARTS = ("line1", "line2", "city", "region", "postcode", "country")


def address_lines(country: str, address: dict) -> list[str]:
    part = {k: str(address.get(k) or "").strip() for k in PARTS}
    other = [str(v).strip() for k, v in address.items() if k not in PARTS and str(v).strip()]
    city, region, code = part["city"], part["region"], part["postcode"]
    if country in ("US", "CA", "AU"):  # town, state and code share a line
        middle = [" ".join(filter(None, [f"{city}," if city and region else city, region, code]))]
    elif country == "IN":
        middle = [" ".join(filter(None, [city, code])), region]
    else:
        middle = [city, region, code]
    return [x for x in [part["line1"], part["line2"], *other, *middle, part["country"]] if x]

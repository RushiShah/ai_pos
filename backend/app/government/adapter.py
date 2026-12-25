"""Stands in for the Indian e-invoice and e-way bill portals and HMRC. Nothing leaves the server."""
import hashlib
import json
import math
from datetime import date, timedelta

from app.core.config import settings
from app.core.errors import AppError


def _digest(kind: str, request: dict) -> str:
    return hashlib.sha256(f"{kind}:{json.dumps(request, sort_keys=True)}".encode()).hexdigest()


def submit(kind: str, request: dict) -> tuple[str, dict]:
    """(reference, response). A real adapter replaces this once the business has an account."""
    if settings.production:
        raise AppError(409, "not_connected", "No connection to the tax authority is set up")
    digest = _digest(kind, request)
    if kind == "e_invoice":
        return digest, {"irn": digest, "simulated": True}
    if kind == "e_way_bill":
        number = str(int(digest, 16))[:12]
        valid = date.today() + timedelta(days=max(math.ceil(request["distance_km"] / 200), 1))
        return number, {"number": number, "valid_until": str(valid), "simulated": True}
    return f"SIM-{digest[:12].upper()}", {"simulated": True}

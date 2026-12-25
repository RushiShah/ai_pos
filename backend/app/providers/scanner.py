"""Stands in for a virus scanner: refuses the industry test file and programs. Plug a real scanner in here."""
from app.core.errors import AppError

EICAR = b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"
PROGRAMS = (b"MZ", b"\x7fELF", b"#!")


def check(data: bytes) -> None:
    if EICAR in data or data.startswith(PROGRAMS):
        raise AppError(422, "file_refused", "This file cannot be accepted")

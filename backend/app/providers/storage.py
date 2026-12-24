"""File storage. Local disk stands in for S3-compatible storage."""
import os
from pathlib import Path

ROOT = Path(os.environ.get("FILES_DIR") or Path(__file__).resolve().parents[2] / "var" / "files")


def put(key: str, data: bytes) -> None:
    """`key` is built from our own ids, never from user input."""
    path = ROOT / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def get(key: str) -> bytes | None:
    path = ROOT / key
    return path.read_bytes() if path.is_file() else None

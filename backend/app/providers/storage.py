"""File storage: local disk, or any S3-compatible store when S3_BUCKET is set."""
import os
from pathlib import Path

from app.providers import scanner

ROOT = Path(os.environ.get("FILES_DIR") or Path(__file__).resolve().parents[2] / "var" / "files")


def _client():
    import boto3  # only needed when files are kept in S3

    # credentials come from the usual AWS_* variables or the machine's role
    return boto3.client("s3", endpoint_url=os.environ.get("S3_ENDPOINT") or None)


def put(key: str, data: bytes) -> None:
    """`key` is built from our own ids, never from user input."""
    scanner.check(data)
    bucket = os.environ.get("S3_BUCKET")
    if bucket:
        _client().put_object(Bucket=bucket, Key=key, Body=data, ServerSideEncryption="AES256")
        return
    path = ROOT / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def get(key: str) -> bytes | None:
    bucket = os.environ.get("S3_BUCKET")
    if bucket:
        try:
            return _client().get_object(Bucket=bucket, Key=key)["Body"].read()
        except Exception as error:
            if getattr(error, "response", {}).get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return None
            raise
    path = ROOT / key
    return path.read_bytes() if path.is_file() else None

"""Give the agent a document through AWS's own write only bucket."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from . import aws
from .config import Settings

BUCKET = "aws-partner-central-marketplace-ephemeral-writeonly-files"  # probe P6 confirmed it works
MB = 1024 * 1024
DOCUMENT_EXTENSIONS = (".doc", ".docx", ".pdf", ".xlsx", ".csv", ".txt")
IMAGE_EXTENSIONS = (".png", ".jpeg", ".jpg")
DOCUMENT_LIMIT, IMAGE_LIMIT = 4.5, 3.75
MAX_DOCUMENTS = 3


def check_file(path: Path | str) -> None:
    path = Path(path)
    ext = path.suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        limit = IMAGE_LIMIT
    elif ext in DOCUMENT_EXTENSIONS:
        limit = DOCUMENT_LIMIT
    else:
        raise ValueError(f"File type {ext or '(none)'} is not allowed. Use doc, docx, pdf, png, jpeg, xlsx, csv or txt.")
    if path.stat().st_size > limit * MB:
        raise ValueError(f"{path.name} is larger than the limit of {limit} MB for this file type.")


def upload(settings: Settings, path: Path | str, client: Any = None, account: str | None = None) -> str:
    """Upload a file. Returns the `s3://...?versionId=...` address the agent needs."""
    path = Path(path)
    check_file(path)
    account = account or aws.account_id(settings)
    safe = re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9._-]", "_", path.name))
    key = f"{account}/{uuid.uuid4()}-{safe}"
    s3 = client if client is not None else aws.client(settings, "s3")
    response = s3.put_object(Bucket=BUCKET, Key=key, Body=path.read_bytes())
    version = response.get("VersionId")
    if not version:
        raise RuntimeError("The upload gave no version id. The agent needs one. Send the text as a text block instead.")
    return f"s3://{BUCKET}/{key}?versionId={version}"


def document_block(filename: str, s3_uri: str) -> dict:
    return {"type": "document", "filename": filename, "s3Uri": s3_uri}


def limit(blocks: list[dict]) -> list[dict]:
    """At most 3 document blocks in one message."""
    count = sum(1 for b in blocks if b.get("type") == "document")
    if count > MAX_DOCUMENTS:
        raise ValueError(f"At most {MAX_DOCUMENTS} documents in one message, got {count}.")
    return blocks

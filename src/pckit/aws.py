"""boto3 sessions and clients for the kit."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from . import __version__, clock
from .config import Settings

PARTNER_CENTRAL = ("partnercentral-selling", "partnercentral-revenue-measurement",
                   "partnercentral-benefits", "partnercentral-account")
SERVICES = PARTNER_CENTRAL + ("s3", "sts", "cloudformation", "events", "sqs")
PARTNER_REGION = "us-east-1"
# Seen in probe P2: right after a partner is made, selling calls fail for a short time with
# AccessDeniedException, reason INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE. A minute later they work.
WARMUP_SECONDS = 120
WARMUP_POLL_SECONDS = 5
WARMUP_REASON = "INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE"
_MARKER = "partner_created.json"
_ACCOUNT_CACHE: dict = {}


def session(settings: Settings) -> boto3.Session:
    """A session from the key file, else from the profile. The key file is read, never printed."""
    if settings.key_file is not None:
        try:
            data = json.loads(Path(settings.key_file).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ValueError(f"The key file {settings.key_file} cannot be read as JSON. Set PCKIT_KEY_FILE to a JSON file "
                             "with aws_access_key_id and aws_secret_access_key.") from None
        missing = [n for n in ("aws_access_key_id", "aws_secret_access_key") if not data.get(n)]
        if missing:
            raise ValueError(f"Key file lacks: {', '.join(missing)}")
        return boto3.Session(aws_access_key_id=data["aws_access_key_id"],
                             aws_secret_access_key=data["aws_secret_access_key"],
                             region_name=data.get("region") or settings.region)
    if settings.profile:
        return boto3.Session(profile_name=settings.profile, region_name=settings.region)
    raise ValueError("No AWS key is set. Set PCKIT_KEY_FILE to a JSON file with aws_access_key_id and aws_secret_access_key, "
                     "or set PCKIT_PROFILE to an AWS profile.")


def client(settings: Settings, service: str, region: str | None = None, session: boto3.Session | None = None,
           cassette=None):
    if service not in SERVICES:
        raise ValueError(f"Service {service!r} is not allowed. Use one of {SERVICES}.")
    if service in PARTNER_CENTRAL:
        region = PARTNER_REGION
    else:
        region = region or settings.region
    config = Config(retries={"mode": "standard", "max_attempts": 5},
                    user_agent_extra=f"{settings.source_product}/{__version__}")
    made = (session or globals()["session"](settings)).client(service, region_name=region, config=config)
    return cassette.wrap(made, service) if cassette is not None else made


def account_id(settings: Settings) -> str:
    key = (str(settings.key_file), settings.profile)
    if key not in _ACCOUNT_CACHE:
        _ACCOUNT_CACHE[key] = client(settings, "sts").get_caller_identity()["Account"]
    return _ACCOUNT_CACHE[key]


def mark_partner_created(settings: Settings, now: datetime | None = None) -> None:
    """Remember when a Sandbox partner was made, so a short delay can be waited out."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    stamp = (now or clock.utcnow()).isoformat()
    (settings.data_dir / _MARKER).write_text(json.dumps({"utc": stamp}), encoding="utf-8")


def in_warmup(settings: Settings, now: datetime | None = None) -> bool:
    path = settings.data_dir / _MARKER
    if not path.exists():
        return False
    created = datetime.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["utc"])
    elapsed = ((now or clock.utcnow()) - created).total_seconds()
    return 0 <= elapsed <= WARMUP_SECONDS


def invoke(settings: Settings, fn: Callable, now: Callable[[], datetime] = clock.utcnow,
           sleep: Callable[[float], None] = time.sleep, **kwargs):
    """Call fn. Wait out the new partner delay (only that reason, only just after a partner was made)."""
    while True:
        try:
            return fn(**kwargs)
        except ClientError as exc:
            reason = exc.response.get("Reason") or exc.response.get("Error", {}).get("Reason")
            if reason == WARMUP_REASON and in_warmup(settings, now()):
                sleep(WARMUP_POLL_SECONDS)
                continue
            raise

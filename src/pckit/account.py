"""The partner account: list partners and make the Sandbox partner."""
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

from . import aws, clock, guard
from .config import Settings

SERVICE = "partnercentral-account"
CONTACT_FIELDS = ("FirstName", "LastName", "Email", "BusinessTitle")
SANDBOX_VERIFICATION_CODE = "123456"  # the Sandbox accepts this code (guide, testing sandbox account)


def _client(settings: Settings, client: Any):
    return client if client is not None else aws.client(settings, SERVICE)


def list_partners(settings: Settings, client=None) -> Iterator[dict]:
    guard.check(settings.catalog, write=False)
    c = _client(settings, client)
    token = None
    while True:
        page = aws.invoke(settings, c.list_partners, Catalog=settings.catalog, **({"NextToken": token} if token else {}))
        yield from page.get("PartnerSummaryList", [])
        token = page.get("NextToken")
        if not token:
            return


def ensure_sandbox_partner(settings: Settings, legal_name: str, alliance_lead: dict, client=None,
                           now: Callable[[], datetime] = clock.utcnow) -> dict:
    """Return the Sandbox partner. Make it if there is none, and note the time (the first calls after
    a new partner can fail for a short time, see aws.invoke)."""
    guard.check(settings.catalog, write=True)
    missing = [f for f in CONTACT_FIELDS if not alliance_lead.get(f)]
    if missing:
        raise ValueError(f"The alliance lead lacks: {', '.join(missing)}")
    c = _client(settings, client)
    existing = list(list_partners(settings, client=c))
    if existing:
        return existing[0]
    created = aws.invoke(settings, c.create_partner, Catalog=settings.catalog, ClientToken=str(uuid.uuid4()),
                         LegalName=legal_name, PrimarySolutionType="SOFTWARE_PRODUCTS",
                         AllianceLeadContact={f: alliance_lead[f] for f in CONTACT_FIELDS},
                         EmailVerificationCode=SANDBOX_VERIFICATION_CODE)
    aws.mark_partner_created(settings, now=now())
    return {k: v for k, v in created.items() if k != "ResponseMetadata"}

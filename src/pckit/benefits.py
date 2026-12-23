"""Benefits and benefit applications (read only)."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from . import aws, guard
from .config import Settings

SERVICE = "partnercentral-benefits"


def _list(settings: Settings, client: Any, method: str, key: str, **extra) -> Iterator[dict]:
    guard.check(settings.catalog, write=False)
    c = client if client is not None else aws.client(settings, SERVICE)
    token = None
    while True:
        page = aws.invoke(settings, getattr(c, method), Catalog=settings.catalog, MaxResults=100, **extra,
                          **({"NextToken": token} if token else {}))
        yield from page.get(key, [])
        token = page.get("NextToken")
        if not token:
            return


def list_benefits(settings: Settings, client=None) -> Iterator[dict]:
    return _list(settings, client, "list_benefits", "BenefitSummaries")


def list_applications(settings: Settings, status=None, client=None) -> Iterator[dict]:
    return _list(settings, client, "list_benefit_applications", "BenefitApplicationSummaries",
                 **({"Status": list(status)} if status else {}))


def list_allocations(settings: Settings, status=None, client=None) -> Iterator[dict]:
    return _list(settings, client, "list_benefit_allocations", "BenefitAllocationSummaries",
                 **({"Status": list(status)} if status else {}))

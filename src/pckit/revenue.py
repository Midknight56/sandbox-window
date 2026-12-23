"""Revenue attributions and their monthly allocations."""
from __future__ import annotations

import calendar
import re
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any

from . import aws, guard
from .config import Settings

SERVICE = "partnercentral-revenue-measurement"
MAX_CHANGES = 250
PERCENT = re.compile(r"\d{1,3}(\.\d{1,2})?")
REQUIRED = ("Action", "EntityType", "EntityIdentifier", "CustomerAwsAccountId", "RevenueSharePercent",
            "EffectiveFrom", "EffectiveUntil")


def _client(settings: Settings, client: Any):
    return client if client is not None else aws.client(settings, SERVICE)


def month_bounds(year: int, month: int) -> tuple[str, str]:
    """First and last day of a month as YYYY-MM-DD."""
    if not 1 <= month <= 12:
        raise ValueError(f"month must be 1 to 12, got {month}")
    last = calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last:02d}"


def create_attribution(settings: Settings, name: str, tenancy_model: str, description: str | None = None,
                       product_identifier: str | None = None, context: dict | None = None, client=None) -> dict:
    guard.check(settings.catalog, write=True)
    body: dict = {"Catalog": settings.catalog, "ClientToken": str(uuid.uuid4()), "Name": name, "TenancyModel": tenancy_model}
    if description:
        body["Description"] = description
    if product_identifier:
        body["ProductIdentifier"] = product_identifier
    if context:
        body["Context"] = context
    return aws.invoke(settings, _client(settings, client).create_revenue_attribution, **body)


def get_attribution(settings: Settings, identifier: str, revision: str | None = None, client=None) -> dict:
    guard.check(settings.catalog, write=False)
    body: dict = {"Catalog": settings.catalog, "Identifier": identifier}
    if revision:
        body["Revision"] = revision
    return aws.invoke(settings, _client(settings, client).get_revenue_attribution, **body)


def list_attributions(settings: Settings, client=None) -> Iterator[dict]:
    guard.check(settings.catalog, write=False)
    c = _client(settings, client)
    token = None
    while True:
        page = aws.invoke(settings, c.list_revenue_attributions, Catalog=settings.catalog, MaxResults=100,
                          **({"NextToken": token} if token else {}))
        yield from page.get("RevenueAttributionSummaries", [])
        token = page.get("NextToken")
        if not token:
            return


def _check_rows(changes: list[dict]) -> None:
    if len(changes) > MAX_CHANGES:
        raise ValueError(f"At most {MAX_CHANGES} changes in one task, got {len(changes)}.")
    for index, row in enumerate(changes, 1):
        missing = [k for k in REQUIRED if k not in row]
        if missing:
            raise ValueError(f"Change {index} lacks: {', '.join(missing)}")
        if not PERCENT.fullmatch(str(row["RevenueSharePercent"])):
            raise ValueError(f"Change {index}: percent {row['RevenueSharePercent']!r} does not match "
                             r"\d{1,3}(\.\d{1,2})? (at most two decimals)")
        if row["Action"] == "UPDATE" and not row.get("RevenueAttributionAllocationId"):
            raise ValueError(f"Change {index}: an UPDATE needs RevenueAttributionAllocationId")


def start_allocations(settings: Settings, identifier: str, revision: str, changes: list[dict], description: str,
                      client=None) -> dict:
    guard.check(settings.catalog, write=True)
    _check_rows(changes)
    return aws.invoke(settings, _client(settings, client).start_revenue_attribution_allocations_task,
                      Catalog=settings.catalog, RevenueAttributionIdentifier=identifier,
                      RevenueAttributionRevision=revision, ClientToken=str(uuid.uuid4()),
                      Description=description, RevenueShareAllocations=changes)


def wait_task(settings: Settings, identifier: str, poll_seconds: int = 5, max_seconds: int = 600,
              sleep: Callable[[float], None] = time.sleep, client=None) -> dict:
    """Poll until COMPLETE or FAILED. The read takes the attribution id only (probe P9)."""
    guard.check(settings.catalog, write=False)
    c = _client(settings, client)
    waited = 0
    while True:
        task = aws.invoke(settings, c.get_revenue_attribution_allocations_task, Catalog=settings.catalog,
                          RevenueAttributionIdentifier=identifier)
        if task.get("Status") in ("COMPLETE", "FAILED"):
            return task
        if waited >= max_seconds:
            raise TimeoutError(f"The allocation task did not finish in {max_seconds} seconds.")
        sleep(poll_seconds)
        waited += poll_seconds


def list_allocations(settings: Settings, identifier: str, after_from: str | None = None,
                     before_from: str | None = None, status: str | None = None, client=None) -> Iterator[dict]:
    guard.check(settings.catalog, write=False)
    kwargs: dict = {"Catalog": settings.catalog, "RevenueAttributionIdentifier": identifier, "MaxResults": 500}
    if after_from:
        kwargs["AfterEffectiveFrom"] = after_from
    if before_from:
        kwargs["BeforeEffectiveFrom"] = before_from
    if status:
        kwargs["StatusFilter"] = status
    c = _client(settings, client)
    token = None
    while True:
        page = aws.invoke(settings, c.list_revenue_attribution_allocations, **kwargs, **({"NextToken": token} if token else {}))
        yield from page.get("RevenueAttributionAllocationSummaries", [])
        token = page.get("NextToken")
        if not token:
            return

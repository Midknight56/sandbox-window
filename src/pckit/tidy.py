"""Move unwanted Sandbox opportunities out of the way.

The service has no call that deletes an opportunity (its operation list holds only DeleteCustomerAccount and
DeleteResourceSnapshotJob), so the only way out is the Closed Lost stage with a reason. Found on the real
Sandbox (22 Dec 2026): the stage cannot change while the review status is Pending Submission or Action Required,
so the route is: set the review to Approved (if it is not), then move to Closed Lost with a reason.
Every call is a Sandbox only write. `wait` is called before each write so a caller can keep to one write a second.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

import botocore.session
from botocore.exceptions import ClientError

from . import guard, redact, selling
from .config import Settings

CLOSE_REASON = "Other"
CLOSED = "Closed Lost"


def _reasons() -> set[str]:
    model = botocore.session.get_session().get_service_model("partnercentral-selling")
    return set(model.shape_for("ClosedLostReason").enum)


def _text(exc: ClientError) -> str:
    error = exc.response.get("Error", {})
    return redact.mask_text(f"{error.get('Code', 'Error')}: {error.get('Message', '')}".strip())


def leftovers(records: Iterable[dict], keep_identifiers: set[str] | None = None, keep_ids: set[str] | None = None) -> list[dict]:
    """The records that are not kept (by partner identifier or by id) and not already Closed Lost."""
    keep_identifiers, keep_ids = keep_identifiers or set(), keep_ids or set()
    out = []
    for record in records:
        if record.get("Id") in keep_ids or record.get("PartnerOpportunityIdentifier") in keep_identifiers:
            continue
        if record.get("LifeCycle", {}).get("Stage") == CLOSED:
            continue
        out.append(record)
    return out


def close_opportunity(settings: Settings, identifier: str, reason: str | None = None, client: Any = None,
                      wait: Callable[[], None] | None = None) -> dict:
    """Close one opportunity. Returns what was done. A service error is raised (close_many reports it instead)."""
    guard.check(settings.catalog, write=True)
    reason = reason or CLOSE_REASON
    if reason not in _reasons():
        raise ValueError(f"{reason!r} is not a closed reason the service lists.")
    wait = wait or (lambda: None)
    life = selling.get_opportunity(settings, identifier, client=client)["LifeCycle"]
    out: dict = {"id": identifier, "stage_before": life.get("Stage"), "review_before": life.get("ReviewStatus"),
                 "steps": [], "closed": False}
    if life.get("Stage") == CLOSED:
        out["skipped"] = "already Closed Lost"
        return out
    if life.get("ReviewStatus") != "Approved":
        wait()
        selling.play_aws_review(settings, identifier, "Approved", client=client)
        out["steps"].append("approve")
    wait()
    selling.update_opportunity(settings, identifier, {"LifeCycle": {"Stage": CLOSED, "ClosedLostReason": reason}}, client=client)
    out["steps"].append("close")
    out["closed"] = True
    return out


def close_many(settings: Settings, records: Iterable[dict], reason: str | None = None, client: Any = None,
               wait: Callable[[], None] | None = None) -> list[dict]:
    """Close each record. An error on one record is reported (masked) and the next record goes on."""
    guard.check(settings.catalog, write=True)
    results = []
    for record in records:
        try:
            results.append(close_opportunity(settings, record["Id"], reason, client=client, wait=wait))
        except ClientError as exc:
            results.append({"id": record["Id"], "closed": False, "steps": [], "error": _text(exc)})
    return results

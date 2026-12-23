"""Opportunities, engagements and the Sandbox only play helpers. Every call checks the catalog guard first."""
from __future__ import annotations

import copy
import uuid
from collections.abc import Iterator
from typing import Any

from botocore.exceptions import ClientError

from . import aws, guard
from .config import Settings

SERVER_FIELDS = ("Arn", "CreatedDate", "OpportunityTeam", "RelatedEntityIdentifiers", "ResponseMetadata")
SERVICE = "partnercentral-selling"


def _client(settings: Settings, client: Any):
    return client if client is not None else aws.client(settings, SERVICE)


def _pages(settings: Settings, fn, key: str, **kwargs) -> Iterator[dict]:
    token = None
    while True:
        call = dict(kwargs)
        if token:
            call["NextToken"] = token
        page = aws.invoke(settings, fn, **call)
        yield from page.get(key, [])
        token = page.get("NextToken")
        if not token:
            return


def to_update_body(record: dict) -> dict:
    """The body of an update from a stored record: `Id` becomes `Identifier`, server fields are dropped.
    Catalog and LastModifiedDate stay."""
    body = copy.deepcopy({k: v for k, v in record.items() if k not in SERVER_FIELDS})
    body["Identifier"] = body.pop("Id")
    return body


def _merge(base: dict, changes: dict) -> None:
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)


def _leaf_paths(changes: dict, prefix: str = "") -> list[str]:
    paths = []
    for key, value in changes.items():
        path = f"{prefix}{key}"
        paths += _leaf_paths(value, path + ".") if isinstance(value, dict) else [path]
    return paths


def _get(data: dict, path: str) -> Any:
    node: Any = data
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def list_opportunities(settings: Settings, stages=None, review_statuses=None, after_modified=None,
                       company_names=None, client=None) -> Iterator[dict]:
    guard.check(settings.catalog, write=False)
    kwargs: dict = {"Catalog": settings.catalog, "MaxResults": 100}
    if stages:
        kwargs["LifeCycleStage"] = list(stages)
    if review_statuses:
        kwargs["LifeCycleReviewStatus"] = list(review_statuses)
    if after_modified:
        kwargs["LastModifiedDate"] = {"AfterLastModifiedDate": after_modified}
    if company_names:
        kwargs["CustomerCompanyName"] = list(company_names)
    c = _client(settings, client)
    return _pages(settings, c.list_opportunities, "OpportunitySummaries", **kwargs)


def get_opportunity(settings: Settings, identifier: str, client=None) -> dict:
    guard.check(settings.catalog, write=False)
    return aws.invoke(settings, _client(settings, client).get_opportunity, Catalog=settings.catalog, Identifier=identifier)


def create_opportunity(settings: Settings, body: dict, client=None) -> dict:
    guard.check(settings.catalog, write=True)
    return aws.invoke(settings, _client(settings, client).create_opportunity, Catalog=settings.catalog,
                      ClientToken=str(uuid.uuid4()), **body)


def update_opportunity(settings: Settings, identifier: str, changes: dict, client=None) -> dict:
    """Read the record, merge the changes into a full copy and send it.
    An update replaces the record, so a partial body is refused (probe P4).
    On ConflictException: read again. If none of the fields in `changes` moved on the server, send once more."""
    guard.check(settings.catalog, write=True)
    c = _client(settings, client)

    def attempt(record: dict) -> dict:
        body = to_update_body(record)
        _merge(body, changes)
        return aws.invoke(settings, c.update_opportunity, **body)

    record = get_opportunity(settings, identifier, client=c)
    try:
        return attempt(record)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "ConflictException":
            raise
        fresh = get_opportunity(settings, identifier, client=c)
        if any(_get(fresh, p) != _get(record, p) for p in _leaf_paths(changes)):
            raise
        return attempt(fresh)


def associate(settings: Settings, identifier: str, entity_type: str, entity_id: str, client=None) -> dict:
    guard.check(settings.catalog, write=True)
    return aws.invoke(settings, _client(settings, client).associate_opportunity, Catalog=settings.catalog,
                      OpportunityIdentifier=identifier, RelatedEntityType=entity_type, RelatedEntityIdentifier=entity_id)


def submit_co_sell(settings: Settings, identifier: str, involvement: str = "Co-Sell", visibility: str = "Full",
                   client=None) -> dict:
    guard.check(settings.catalog, write=True)
    return aws.invoke(settings, _client(settings, client).start_engagement_from_opportunity_task,
                      Catalog=settings.catalog, ClientToken=str(uuid.uuid4()), Identifier=identifier,
                      AwsSubmission={"InvolvementType": involvement, "Visibility": visibility})


def aws_summary(settings: Settings, identifier: str, client=None) -> dict:
    guard.check(settings.catalog, write=False)
    return aws.invoke(settings, _client(settings, client).get_aws_opportunity_summary, Catalog=settings.catalog,
                      RelatedOpportunityIdentifier=identifier)


def list_solutions(settings: Settings, client=None) -> Iterator[dict]:
    guard.check(settings.catalog, write=False)
    c = _client(settings, client)
    return _pages(settings, c.list_solutions, "SolutionSummaries", Catalog=settings.catalog, MaxResults=100)


def list_invitations(settings: Settings, statuses=("PENDING",), payload_types=None, client=None) -> Iterator[dict]:
    guard.check(settings.catalog, write=False)
    kwargs: dict = {"Catalog": settings.catalog, "ParticipantType": "RECEIVER", "Status": list(statuses), "MaxResults": 100}
    if payload_types:
        kwargs["PayloadType"] = list(payload_types)
    c = _client(settings, client)
    return _pages(settings, c.list_engagement_invitations, "EngagementInvitationSummaries", **kwargs)


def reject_invitation(settings: Settings, identifier: str, reason: str, client=None) -> dict:
    guard.check(settings.catalog, write=True)
    return aws.invoke(settings, _client(settings, client).reject_engagement_invitation, Catalog=settings.catalog,
                      Identifier=identifier, RejectionReason=reason)


def accept_invitation(settings: Settings, identifier: str, client=None) -> dict:
    guard.check(settings.catalog, write=True)
    return aws.invoke(settings, _client(settings, client).start_engagement_by_accepting_invitation_task,
                      Catalog=settings.catalog, ClientToken=str(uuid.uuid4()), Identifier=identifier)


def _sandbox_only(settings: Settings) -> None:
    guard.check(settings.catalog, write=True)
    if settings.catalog != "Sandbox":
        raise guard.LiveCatalogRefused("This helper plays the AWS side and works in the Sandbox only.")


def play_aws_review(settings: Settings, identifier: str, status: str, comments: str | None = None, client=None) -> dict:
    """Play the AWS review in the Sandbox: set the review status to Approved or Action Required."""
    _sandbox_only(settings)
    if status not in ("Approved", "Action Required"):
        raise ValueError("status must be 'Approved' or 'Action Required'")
    life: dict = {"ReviewStatus": status}
    if comments:
        life["ReviewComments"] = comments
    return update_opportunity(settings, identifier, {"LifeCycle": life}, client=client)


def play_aws_referral(settings: Settings, body: dict, client=None) -> dict:
    """Make an opportunity that came from AWS, in the Sandbox."""
    _sandbox_only(settings)
    referral = copy.deepcopy(body)
    referral["Origin"] = "AWS Referral"
    return create_opportunity(settings, referral, client=client)

"""Fixture files: invented customers and opportunities. Checked before anything is sent."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import botocore.session
import yaml

from pckit import clock

from . import paths

SERVICE = "partnercentral-selling"
DEFAULT_USE_CASE = "AI Machine Learning and Analytics"      # a value from the service list (probe P4)
DEFAULT_SALES_ACTIVITIES = ["Initialized discussions with customer"]
DEFAULT_OTHER_SOLUTION = "A hosted tool for small businesses."   # lets an opportunity reach Business Validation with no listed solution
DEFAULT_STATE, DEFAULT_POSTAL = "Texas", "75001"            # needed once an opportunity is approved or an AWS referral (P4, P11)
EARLY_STAGES = ("Prospect", "Qualified", "Technical Validation", "Business Validation")
_REL = re.compile(r"^([+-])(\d+)d$")
_INLINE = re.compile(r"\{date:([+-]\d+)d\}")


class FixtureError(ValueError):
    """A fixture file is not valid. The text names the file, the opportunity and the field."""


@dataclass
class Opp:
    key: str
    company: str
    website: str
    industry: str
    country: str
    title: str
    problem: str
    delivery_models: list[str]
    monthly_spend_usd: float
    stage: str
    target_close: str
    next_steps: str
    primary_need: str
    opportunity_type: str
    contacts: list[dict]
    submit: bool = False
    aws_review: str | None = None
    aws_review_comments: str | None = None
    origin: str = "Partner Referral"
    customer_aws_account: str | None = None
    closed_lost_reason: str | None = None
    revenue_share_percent: str | None = None
    create_target_close: str | None = None
    other_solution: str = DEFAULT_OTHER_SOLUTION
    state: str = DEFAULT_STATE
    postal_code: str = DEFAULT_POSTAL
    use_case: str = DEFAULT_USE_CASE
    sales_activities: list[str] = field(default_factory=lambda: list(DEFAULT_SALES_ACTIVITIES))


@dataclass
class Fixture:
    name: str
    partner_solution: str
    opportunities: list[Opp]
    attribution: dict | None = None
    allocation_month_offset: int = 0
    path: Path | None = None


_ENUMS: dict[str, set[str]] = {}


def _enum(shape: str) -> set[str]:
    if not _ENUMS:
        model = botocore.session.get_session().get_service_model(SERVICE)
        for name in ("Industry", "Stage", "PrimaryNeedFromAws", "DeliveryModel", "OpportunityType",
                     "OpportunityOrigin", "CountryCode", "ClosedLostReason", "ReviewStatus"):
            _ENUMS[name] = set(model.shape_for(name).enum)
    return _ENUMS[shape]


def available() -> list[str]:
    return sorted(p.stem for p in paths.fixtures_dir().glob("*.yaml"))


def find(name: str) -> Path:
    path = paths.fixtures_dir() / f"{name}.yaml"
    if not path.exists():
        raise FixtureError(f"Fixture {name!r} was not found. Choose one of: {', '.join(available()) or 'none'}.")
    return path


def _date(text: str, now: datetime) -> str:
    match = _REL.match(text)
    if match:
        days = int(match.group(2)) * (1 if match.group(1) == "+" else -1)
        return (now + timedelta(days=days)).date().isoformat()
    return text


def _inline(text: str, now: datetime) -> str:
    return _INLINE.sub(lambda m: (now + timedelta(days=int(m.group(1)))).date().isoformat(), text)


def load(path: Path | str, now: Callable[[], datetime] = clock.utcnow) -> Fixture:
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    when = now()
    ops: list[Opp] = []
    seen: set[str] = set()
    for index, item in enumerate(raw.get("opportunities", []), 1):
        where = f"{path.name}, opportunity {index} ({item.get('key', '?')})"

        def bad(field_name: str, why: str) -> FixtureError:
            return FixtureError(f"{where}: {field_name} {why}")

        try:
            op = Opp(**{k: v for k, v in item.items()})
        except TypeError as exc:
            raise FixtureError(f"{where}: {exc}") from None
        if op.key in seen:
            raise bad("key", "is used twice")
        seen.add(op.key)
        if len(f"sbw:{raw['name']}:{op.key}") > 64:
            raise bad("key", "makes an identifier longer than 64 characters")
        if not op.company.endswith("(fictional)"):
            raise bad("company", "must end with (fictional)")
        if not op.website.startswith("https://example.com/"):
            raise bad("website", "must start with https://example.com/")
        for contact in op.contacts:
            if not str(contact.get("email", "")).endswith("@example.com"):
                raise bad("contacts.email", "must end with @example.com")
        for name, shape, value in (("industry", "Industry", op.industry), ("stage", "Stage", op.stage),
                                   ("primary_need", "PrimaryNeedFromAws", op.primary_need),
                                   ("opportunity_type", "OpportunityType", op.opportunity_type),
                                   ("origin", "OpportunityOrigin", op.origin), ("country", "CountryCode", op.country)):
            if value not in _enum(shape):
                raise bad(name, f"has the value {value!r}, which the service does not list")
        for value in op.delivery_models:
            if value not in _enum("DeliveryModel"):
                raise bad("delivery_models", f"has the value {value!r}, which the service does not list")
        if op.closed_lost_reason and op.closed_lost_reason not in _enum("ClosedLostReason"):
            raise bad("closed_lost_reason", f"has the value {op.closed_lost_reason!r}, which the service does not list")
        if op.aws_review and op.aws_review not in ("Approved", "Action Required"):
            raise bad("aws_review", "must be Approved or Action Required")
        if op.aws_review and not op.submit:
            raise bad("aws_review", "needs submit: true")
        if not 20 <= len(op.problem.strip()) <= 2000:
            raise bad("problem", "must be 20 to 2000 characters")
        if len(op.title) > 255:
            raise bad("title", "must be at most 255 characters")
        op.problem = op.problem.strip()
        op.next_steps = _inline(op.next_steps, when)
        if len(op.next_steps) > 255:
            raise bad("next_steps", "is longer than 255 characters once the dates are filled in")
        op.target_close = _date(str(op.target_close), when)
        # The service refuses a target close date that is not in the future when an opportunity is made (live, 22 Dec 2026).
        op.create_target_close = op.target_close if op.target_close > when.date().isoformat() else _date("+30d", when)
        if op.customer_aws_account is not None:
            op.customer_aws_account = str(op.customer_aws_account)
        if op.revenue_share_percent is not None:
            op.revenue_share_percent = str(op.revenue_share_percent)
        ops.append(op)
    return Fixture(name=raw["name"], partner_solution=raw.get("partner_solution", "S-1234567"), opportunities=ops,
                   attribution=raw.get("attribution"), allocation_month_offset=int(raw.get("allocation_month_offset", 0)),
                   path=path)


def identifier(fixture_name: str, key: str) -> str:
    return f"sbw:{fixture_name}:{key}"


def to_create_body(op: Opp, fixture_name: str) -> dict:
    """The exact CreateOpportunity body (without Catalog and ClientToken). Every opportunity starts at Prospect:
    the Sandbox lets the stage change only after the review status is set (live, 22 Dec 2026), so the seed moves it up."""
    account: dict[str, Any] = {"CompanyName": op.company, "WebsiteUrl": op.website, "Industry": op.industry,
                               "Address": {"CountryCode": op.country, "StateOrRegion": op.state, "PostalCode": op.postal_code}}
    if op.customer_aws_account:
        account["AwsAccountId"] = op.customer_aws_account
    stage = "Prospect"
    return {
        "PartnerOpportunityIdentifier": identifier(fixture_name, op.key),
        "Origin": op.origin,
        "OpportunityType": op.opportunity_type,
        "PrimaryNeedsFromAws": [op.primary_need],
        "Customer": {"Account": account,
                     "Contacts": [{"FirstName": c["first_name"], "LastName": c["last_name"], "Email": c["email"],
                                   "BusinessTitle": c["title"]} for c in op.contacts]},
        "Project": {"Title": op.title, "CustomerBusinessProblem": op.problem, "DeliveryModels": list(op.delivery_models),
                    "CustomerUseCase": op.use_case, "SalesActivities": list(op.sales_activities),
                    "OtherSolutionDescription": op.other_solution,
                    "ExpectedCustomerSpend": [{"Amount": f"{float(op.monthly_spend_usd):.2f}", "CurrencyCode": "USD",
                                               "Frequency": "Monthly", "TargetCompany": "AWS"}]},
        "LifeCycle": {"Stage": stage, "TargetCloseDate": op.create_target_close or op.target_close, "NextSteps": op.next_steps},
    }

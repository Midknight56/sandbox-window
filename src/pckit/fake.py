"""An in memory stand in for Partner Central, for tests of our own logic.

Every rule carries a comment `# source: guide <page>` or `# source: probe P<n>` (or says it is unverified).
`tests/contract` runs the same checks on this fake and, when asked, on the real Sandbox.
"""
from __future__ import annotations

import copy
import json
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError

from . import clock as clock_module
from .agent_reply import AgentTurn, parse_turn

PERCENT = re.compile(r"\d{1,3}(\.\d{1,2})?")
LAUNCH_STAGES = ("Committed", "Launched")
# source: probe P4. These fields cannot change once the review status is Approved.
LOCKED_PATHS = ("Customer.Account.CompanyName", "Customer.Account.WebsiteUrl",
                "Customer.Account.Address.CountryCode", "Customer.Account.Address.StateOrRegion",
                "Project.Title", "Project.SalesActivities")
SAMPLE_SESSION = "session-001eea43-1b0f-4883-b39f-00c9a327ccff"


def client_error(code: str, message: str, operation: str = "Operation", reason: str | None = None,
                 status: int = 400, error_list: list[dict] | None = None) -> ClientError:
    response: dict = {"Error": {"Code": code, "Message": message}, "Message": message,
                      "ResponseMetadata": {"HTTPStatusCode": status}}
    if reason:
        response["Reason"] = reason
    if error_list:
        response["ErrorList"] = error_list
    return ClientError(response, operation)


def _get(data: dict, path: str) -> Any:
    node: Any = data
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _merge(base: dict, extra: dict) -> None:
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)


def _as_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _page(items: list, kwargs: dict, key: str, default: int = 100) -> dict:
    size = int(kwargs.get("MaxResults") or default)
    start = int(kwargs.get("NextToken") or 0)
    chunk = items[start:start + size]
    out: dict = {key: chunk}
    if start + size < len(items):
        out["NextToken"] = str(start + size)
    return out


class FakePartnerCentral:
    def __init__(self, clock: Callable[[], datetime] = clock_module.utcnow, account: str = "111122223333"):
        self.clock = clock
        self.account = account
        self.opportunities: dict[str, dict] = {}
        self.referrals: list[dict] = []
        self.solutions: set[str] = set()
        self.invitations: list[dict] = []
        self.partners: list[dict] = []
        self.benefits: list[dict] = []
        self.benefit_applications: list[dict] = []
        self.benefit_allocations: list[dict] = []
        self.attributions: dict[str, dict] = {}
        self.allocations: dict[str, list[dict]] = {}
        self.tasks: dict[str, dict] = {}
        self.s3_objects: list[dict] = []
        self.before_update: Callable[[], None] | None = None
        self.keep_hook = False
        self.task_polls_before_done = 0
        self.partner_warmup_seconds = 0
        self._tokens: dict[tuple, Any] = {}
        self._n = 16579400
        self._last_stamp = datetime(2000, 1, 1, tzinfo=timezone.utc)

    # ---- helpers
    def add_solution(self, identifier: str) -> None:
        self.solutions.add(identifier)

    def _stamp(self) -> datetime:
        stamp = max(self.clock(), self._last_stamp + timedelta(milliseconds=1))
        self._last_stamp = stamp
        return stamp

    def _next(self) -> int:
        self._n += 1
        return self._n

    def touch(self, identifier: str, partial: dict) -> None:
        """Change a record as if someone else did. The modified date moves."""
        record = self.opportunities[identifier]
        _merge(record, partial)
        record["LastModifiedDate"] = self._stamp()

    def client(self, service: str) -> Any:
        return {"partnercentral-selling": _Selling, "partnercentral-revenue-measurement": _Revenue,
                "partnercentral-benefits": _Benefits, "partnercentral-account": _Account,
                "s3": _S3, "sts": _Sts}[service](self)

    def agent(self, turns: list[dict]) -> "FakeAgent":
        return FakeAgent(turns)

    def _need_sandbox(self, catalog: str, operation: str) -> None:
        if catalog != "Sandbox":  # source: probe P1 (the key can only use the Sandbox catalog)
            raise client_error("AccessDeniedException", "The key may use the Sandbox catalog only.", operation, status=403)

    def _need_partner_ready(self, operation: str) -> None:
        created = getattr(self, "_partner_created", None)
        if self.partner_warmup_seconds and created is not None:  # source: probe P2
            if (self.clock() - created).total_seconds() < self.partner_warmup_seconds:
                raise client_error("AccessDeniedException",
                                   "This action requires an active AWS Partner benefit.", operation,
                                   reason="INCOMPATIBLE_BENEFIT_AWS_PARTNER_STATE")


class _Base:
    def __init__(self, pc: FakePartnerCentral):
        self.pc = pc

    @staticmethod
    def _ok(body: dict) -> dict:
        return {**copy.deepcopy(body), "ResponseMetadata": {"HTTPStatusCode": 200}}


class _Selling(_Base):
    def _record(self, identifier: str, operation: str) -> dict:
        if identifier not in self.pc.opportunities:
            raise client_error("ResourceNotFoundException", f"Opportunity {identifier} was not found.", operation, status=404)
        return self.pc.opportunities[identifier]

    def create_opportunity(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "CreateOpportunity")
        self.pc._need_partner_ready("CreateOpportunity")
        token = ("create", kw["ClientToken"])
        if token in self.pc._tokens:
            return copy.deepcopy(self.pc._tokens[token])
        life = kw.get("LifeCycle", {})
        target = life.get("TargetCloseDate")
        if target and str(target) <= self.pc.clock().date().isoformat():  # source: live smoke 22 Dec 2026
            raise client_error("ValidationException", "BUSINESS_VALIDATION_EXCEPTION lifeCycle.targetCloseDate:Invalid Data: "
                               "Target Close Date should be a future date", "CreateOpportunity", reason="BUSINESS_VALIDATION_FAILED",
                               error_list=[{"FieldName": "lifeCycle.targetCloseDate", "Code": "BUSINESS_VALIDATION_EXCEPTION",
                                            "Message": "Invalid Data: Target Close Date should be a future date"}])
        ident = kw.get("PartnerOpportunityIdentifier", "")
        taken = [o["PartnerOpportunityIdentifier"] for o in self.pc.opportunities.values()] + \
                [r["PartnerOpportunityIdentifier"] for r in self.pc.referrals]
        if ident and ident in taken:  # source: live smoke 22 Dec 2026. The identifier stays reserved, even for a referral.
            raise client_error("ValidationException", 'BUSINESS_VALIDATION_EXCEPTION partnerOpportunityIdentifier:Please enter a unique '
                               'value for the "Partner CRM Unique Identifier" field.', "CreateOpportunity",
                               reason="BUSINESS_VALIDATION_FAILED",
                               error_list=[{"FieldName": "partnerOpportunityIdentifier", "Code": "BUSINESS_VALIDATION_EXCEPTION",
                                            "Message": 'Please enter a unique value for the "Partner CRM Unique Identifier" field.'}])
        oid = f"O{self.pc._next()}"
        if kw.get("Origin") == "AWS Referral":  # source: live smoke. It is made, but never listed and never read back.
            self.pc.referrals.append({"Id": oid, "PartnerOpportunityIdentifier": ident})
            result = {"Id": oid, "PartnerOpportunityIdentifier": ident, "LastModifiedDate": self.pc._stamp()}
            self.pc._tokens[token] = result
            return copy.deepcopy(result)
        now = self.pc._stamp()
        record = {"Catalog": "Sandbox", "Id": oid, "Arn": f"arn:aws:partnercentral:us-east-1:{self.pc.account}:catalog/Sandbox/opportunity/{oid}",
                  "PartnerOpportunityIdentifier": kw.get("PartnerOpportunityIdentifier", ""),
                  "NationalSecurity": kw.get("NationalSecurity", "No"),
                  "PrimaryNeedsFromAws": copy.deepcopy(kw.get("PrimaryNeedsFromAws", [])),
                  "OpportunityType": kw.get("OpportunityType", "Net New Business"),
                  "Origin": kw.get("Origin", "Partner Referral"),
                  "Customer": copy.deepcopy(kw.get("Customer", {})), "Project": copy.deepcopy(kw.get("Project", {})),
                  "Marketing": copy.deepcopy(kw.get("Marketing", {"Source": "None"})),
                  "LifeCycle": {"ReviewStatus": "Pending Submission", **copy.deepcopy(kw.get("LifeCycle", {}))},
                  "RelatedEntityIdentifiers": {"Solutions": [], "AwsProducts": [], "AwsMarketplaceOffers": [],
                                               "AwsMarketplaceOfferSets": [], "AwsMarketplaceSolutions": [],
                                               "AwsMarketplaceProducts": []},
                  "OpportunityTeam": [{"Email": "owner@example.com", "FirstName": "Pat", "LastName": "Owner",
                                       "BusinessTitle": "OpportunityOwner"}],
                  "CreatedDate": now, "LastModifiedDate": now}
        record["Customer"].setdefault("Contacts", [])
        self.pc.opportunities[oid] = record
        result = {"Id": oid, "PartnerOpportunityIdentifier": record["PartnerOpportunityIdentifier"], "LastModifiedDate": now}
        self.pc._tokens[token] = result
        return copy.deepcopy(result)

    def get_opportunity(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "GetOpportunity")
        self.pc._need_partner_ready("GetOpportunity")
        return self._ok(self._record(kw["Identifier"], "GetOpportunity"))

    def list_opportunities(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "ListOpportunities")
        self.pc._need_partner_ready("ListOpportunities")
        items = list(self.pc.opportunities.values())
        if kw.get("LifeCycleStage"):
            items = [o for o in items if o["LifeCycle"].get("Stage") in kw["LifeCycleStage"]]
        if kw.get("LifeCycleReviewStatus"):
            items = [o for o in items if o["LifeCycle"].get("ReviewStatus") in kw["LifeCycleReviewStatus"]]
        if kw.get("CustomerCompanyName"):
            items = [o for o in items if o["Customer"]["Account"].get("CompanyName") in kw["CustomerCompanyName"]]
        after = (kw.get("LastModifiedDate") or {}).get("AfterLastModifiedDate")
        if after:
            items = [o for o in items if o["LastModifiedDate"] > _as_datetime(after)]
        out = _page(copy.deepcopy(items), kw, "OpportunitySummaries")
        out["ResponseMetadata"] = {"HTTPStatusCode": 200}
        return out

    def update_opportunity(self, **kw):
        pc = self.pc
        pc._need_sandbox(kw["Catalog"], "UpdateOpportunity")
        hook = pc.before_update
        if hook:
            if not pc.keep_hook:
                pc.before_update = None
            hook()
        record = self._record(kw["Identifier"], "UpdateOpportunity")
        # source: guide (UpdateOpportunity) and probe P4: the date must match, else ConflictException.
        if _as_datetime(kw["LastModifiedDate"]) != record["LastModifiedDate"]:
            raise client_error("ConflictException", "The opportunity was changed after you read it.", "UpdateOpportunity", status=409)
        body = {k: v for k, v in kw.items() if k not in ("Catalog", "Identifier", "LastModifiedDate")}
        errors: list[dict] = []
        if record["LifeCycle"].get("ReviewStatus") == "Approved":  # source: probe P4
            for path in LOCKED_PATHS:
                if _get(record, path) != _get(body, path):
                    low = path[0].lower() + path[1:]
                    low = ".".join(p[0].lower() + p[1:] for p in path.split("."))
                    errors.append({"FieldName": low, "Code": "ACTION_NOT_PERMITTED",
                                   "Message": f"You cannot perform UpdateSandbox action. {low} is not editable if status is Approved"})
        new_life, old_life = body.get("LifeCycle") or {}, record["LifeCycle"]
        stage = new_life.get("Stage")
        status = old_life.get("ReviewStatus")
        if stage and stage != old_life.get("Stage"):  # source: live experiments 22 Dec 2026
            if status == "Pending Submission":
                errors.append({"FieldName": "", "Code": "ACTION_NOT_PERMITTED", "Message":
                               "You cannot perform UpdateSandbox action. You can not update the stage when Opportunity status is Pending Submission."})
            elif status == "Action Required":
                errors.append({"FieldName": "lifeCycle.stage", "Code": "ACTION_NOT_PERMITTED", "Message":
                               "You cannot perform UpdateSandbox action. lifeCycle.stage is not editable if status is Action Required"})
            elif stage in ("Qualified", "Technical Validation", "Business Validation") and not (
                    [x for x in record["RelatedEntityIdentifiers"]["Solutions"] if x in pc.solutions]
                    or (body.get("Project") or record["Project"]).get("OtherSolutionDescription")):
                errors.append({"FieldName": "relatedEntityIdentifiers.solutions", "Code": "BUSINESS_VALIDATION_EXCEPTION", "Message":
                               "Associate atleast one solution OR include the OtherSolutionDescription if you not have an active solution."})
        if status == "Approved" and new_life.get("ReviewStatus", status) != "Approved":  # source: live experiment
            errors.append({"FieldName": "lifeCycle.reviewStatus", "Code": "ACTION_NOT_PERMITTED", "Message":
                           "You cannot perform UpdateSandbox action. lifeCycle.reviewStatus is not editable if status is Approved"})
        if stage in LAUNCH_STAGES:  # source: probe P4
            merged = copy.deepcopy(record)
            _merge(merged, body)
            if not [s for s in record["RelatedEntityIdentifiers"]["Solutions"] if s in pc.solutions]:
                errors.append({"FieldName": "relatedEntityIdentifiers.solutions", "Code": "BUSINESS_VALIDATION_EXCEPTION",
                               "Message": f'Specify a valid solution before moving the opportunity to "Committed" or "Launched" stage.'})
            for path, low in (("Project.CustomerUseCase", "project.customerUseCase"),
                              ("Project.SalesActivities", "project.salesActivities"),
                              ("Customer.Account.Address.StateOrRegion", "customer.account.address.stateOrRegion")):
                if not _get(merged, path):
                    errors.append({"FieldName": low, "Code": "REQUIRED_FIELD_MISSING", "Message": f"{low} is required"})
        if errors:
            text = ";".join(f"{e['Code']} {e['FieldName']}:{e['Message']}" if e["FieldName"] else f"{e['Code']}:{e['Message']}" for e in errors)
            raise client_error("ValidationException", text, "UpdateOpportunity", reason="BUSINESS_VALIDATION_FAILED", error_list=errors)
        for key, value in body.items():
            record[key] = copy.deepcopy(value)
        record["LastModifiedDate"] = pc._stamp()
        return {"Id": record["Id"], "LastModifiedDate": record["LastModifiedDate"], "ResponseMetadata": {"HTTPStatusCode": 200}}

    def associate_opportunity(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "AssociateOpportunity")
        record = self._record(kw["OpportunityIdentifier"], "AssociateOpportunity")
        entity, ident = kw["RelatedEntityType"], kw["RelatedEntityIdentifier"]
        if entity == "Solutions" and ident not in self.pc.solutions:  # source: probe P4 (S-1234567 was refused)
            text = f"The solutions :[{ident}] added to the opportunity is not Valid."
            raise client_error("ValidationException", f"BUSINESS_VALIDATION_EXCEPTION relatedEntityIdentifiers.solutions:{text}",
                               "AssociateOpportunity", reason="BUSINESS_VALIDATION_FAILED",
                               error_list=[{"FieldName": "relatedEntityIdentifiers.solutions", "Message": text,
                                            "Code": "BUSINESS_VALIDATION_EXCEPTION"}])
        record["RelatedEntityIdentifiers"].setdefault(entity, []).append(ident)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def start_engagement_from_opportunity_task(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "StartEngagementFromOpportunityTask")
        record = self._record(kw["Identifier"], "StartEngagementFromOpportunityTask")
        # source: live experiment 22 Dec 2026. After the submit task the review status is still Pending Submission.
        record["LastModifiedDate"] = self.pc._stamp()
        return {"TaskId": f"task-{uuid.uuid4().hex[:12]}", "TaskStatus": "COMPLETE", "OpportunityId": record["Id"],
                "ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_aws_opportunity_summary(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "GetAwsOpportunitySummary")
        record = self._record(kw["RelatedOpportunityIdentifier"], "GetAwsOpportunitySummary")
        # source: probe P7. CosellMotion is present. Insights.OpportunityQuality.Score is not.
        return self._ok({"RelatedOpportunityId": record["Id"], "Catalog": "Sandbox", "CosellMotion": "Yes",
                         "Origin": record["Origin"], "LifeCycle": record["LifeCycle"]})

    def list_solutions(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "ListSolutions")
        items = [{"Catalog": "Sandbox", "Id": s, "Name": s, "Status": "Active"} for s in sorted(self.pc.solutions)]
        if kw.get("Identifier"):
            items = [i for i in items if i["Id"] in kw["Identifier"]]
        return {**_page(items, kw, "SolutionSummaries"), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def list_engagement_invitations(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "ListEngagementInvitations")
        items = [i for i in self.pc.invitations if i.get("ParticipantType", kw["ParticipantType"]) == kw["ParticipantType"]]
        if kw.get("Status"):
            items = [i for i in items if i["Status"] in kw["Status"]]
        if kw.get("PayloadType"):
            items = [i for i in items if i.get("PayloadType") in kw["PayloadType"]]
        return {**_page(copy.deepcopy(items), kw, "EngagementInvitationSummaries"), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def _invitation(self, identifier: str, operation: str) -> dict:
        for item in self.pc.invitations:
            if item["Id"] == identifier:
                return item
        raise client_error("ResourceNotFoundException", f"Invitation {identifier} was not found.", operation, status=404)

    def reject_engagement_invitation(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "RejectEngagementInvitation")
        self._invitation(kw["Identifier"], "RejectEngagementInvitation")["Status"] = "REJECTED"
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def start_engagement_by_accepting_invitation_task(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "StartEngagementByAcceptingInvitationTask")
        self._invitation(kw["Identifier"], "StartEngagementByAcceptingInvitationTask")["Status"] = "ACCEPTED"
        return {"TaskId": f"task-{uuid.uuid4().hex[:12]}", "TaskStatus": "COMPLETE", "ResponseMetadata": {"HTTPStatusCode": 200}}


class _Revenue(_Base):
    def create_revenue_attribution(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "CreateRevenueAttribution")
        token = ("attribution", kw["ClientToken"])
        if token in self.pc._tokens:
            return copy.deepcopy(self.pc._tokens[token])
        aid = f"ra-{self.pc._next():013d}"
        record = {"Id": aid, "Arn": f"arn:aws:partnercentral:us-east-1:{self.pc.account}:catalog/Sandbox/revenue-attribution/{aid}",
                  "Name": kw["Name"], "Description": kw.get("Description", ""), "TenancyModel": kw["TenancyModel"],
                  "Revision": "1", "LatestRevision": "1", "Catalog": "Sandbox", "CreatedDate": self.pc._stamp()}
        self.pc.attributions[aid] = record
        self.pc.allocations[aid] = []
        self.pc._tokens[token] = {k: record[k] for k in ("Id", "Arn", "Name", "Description", "TenancyModel", "Revision")}
        return self._ok(self.pc._tokens[token])

    def _attribution(self, identifier: str, operation: str) -> dict:
        if identifier not in self.pc.attributions:
            raise client_error("ResourceNotFoundException", f"{identifier} was not found.", operation, status=404)
        return self.pc.attributions[identifier]

    def get_revenue_attribution(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "GetRevenueAttribution")
        return self._ok(self._attribution(kw["Identifier"], "GetRevenueAttribution"))

    def list_revenue_attributions(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "ListRevenueAttributions")
        return {**_page(copy.deepcopy(list(self.pc.attributions.values())), kw, "RevenueAttributionSummaries"),
                "ResponseMetadata": {"HTTPStatusCode": 200}}

    def start_revenue_attribution_allocations_task(self, **kw):
        pc = self.pc
        pc._need_sandbox(kw["Catalog"], "StartRevenueAttributionAllocationsTask")
        aid = kw["RevenueAttributionIdentifier"]
        attribution = self._attribution(aid, "StartRevenueAttributionAllocationsTask")
        rows = kw["RevenueShareAllocations"]
        for i, row in enumerate(rows, 1):  # source: probe P10 case e (refused before it is sent)
            if not PERCENT.fullmatch(str(row["RevenueSharePercent"])):
                raise client_error("ValidationException",
                                   f"1 validation error detected: Value '{row['RevenueSharePercent']}' at "
                                   f"'revenueShareAllocations.{i}.member.revenueSharePercent' failed to satisfy constraint: "
                                   f"Member must satisfy regular expression pattern: \\d{{1,3}}(\\.\\d{{1,2}})?",
                                   "StartRevenueAttributionAllocationsTask")
        if kw["RevenueAttributionRevision"] != attribution["Revision"]:
            # source: unverified. Probe P10 case c has not run. The guide hints at a conflict.
            raise client_error("ConflictException", "The revision is old.", "StartRevenueAttributionAllocationsTask", status=409)
        errors, applied = [], copy.deepcopy(pc.allocations[aid])
        for row in rows:
            error = self._check_row(row, applied, aid)
            if error:
                errors.append({"EntityType": row["EntityType"], "EntityId": row["EntityIdentifier"],
                               "CustomerAwsAccountId": row["CustomerAwsAccountId"], "EffectiveFrom": row["EffectiveFrom"],
                               "EffectiveUntil": row["EffectiveUntil"], "Action": row["Action"],
                               "ErrorCode": error[0], "ErrorMessage": error[1],
                               **({"RevenueAttributionAllocationId": row["RevenueAttributionAllocationId"]}
                                  if row.get("RevenueAttributionAllocationId") else {})})
        task_id = f"raatask-{pc._next():013d}"
        started = pc._stamp()
        if errors:  # source: probe P9. A task with any error fails and applies nothing.
            final = {"TaskId": task_id, "Status": "FAILED", "ErrorDetailList": errors}
        else:
            pc.allocations[aid] = applied
            attribution["Revision"] = attribution["LatestRevision"] = str(int(attribution["Revision"]) + 1)
            final = {"TaskId": task_id, "Status": "COMPLETE"}
        pc.tasks[aid] = {"final": {**final, "Catalog": "Sandbox", "StartedAt": started, "EndedAt": pc._stamp(),
                                   "TotalRevenueAttributionAllocationRecords": len(rows),
                                   "Description": kw.get("Description", "")}, "polls_left": pc.task_polls_before_done}
        return self._ok({"TaskId": task_id, "Status": "IN_PROGRESS", "Catalog": "Sandbox", "StartedAt": started,
                         "TotalRevenueAttributionAllocationRecords": len(rows)})

    def _check_row(self, row: dict, applied: list[dict], aid: str) -> tuple[str, str] | None:
        pc = self.pc
        year, month = int(row["EffectiveFrom"][:4]), int(row["EffectiveFrom"][5:7])
        existing = None
        if row["Action"] == "UPDATE":
            existing = next((a for a in applied if a["RevenueAttributionAllocationId"] == row.get("RevenueAttributionAllocationId")), None)
            if existing is None:
                return "RESOURCE_NOT_FOUND", "The allocation was not found."
        elif row["EntityType"] == "OPPORTUNITY":
            record = pc.opportunities.get(row["EntityIdentifier"])
            if record is None:  # source: probe P10 case d
                return "RESOURCE_NOT_FOUND", ("We couldn't find the following offers or opportunities, or you don't have "
                                              "access to them. Verify the IDs and your permissions.")
            if record["LifeCycle"].get("Stage") != "Launched":  # source: probe P9
                return "INVALID_VALUE", "The opportunity must be in the Launched stage. Update it in AWS Partner Central, or choose another opportunity."
        if not clock_module.is_open(pc.clock(), year, month):  # source: guide (revenue measurement testing), the lock
            return "IMMUTABLE_ALLOCATION", "The month is locked."
        others = sum(Decimal(a["RevenueSharePercent"]) for a in applied
                     if a["Status"] == "ACTIVE" and a["EffectiveFrom"][:7] == row["EffectiveFrom"][:7] and a is not existing)
        if others + Decimal(row["RevenueSharePercent"]) > 100:  # source: guide, as the plan words it (sum per attribution and month)
            return "ALLOCATION_CAP_EXCEEDED", "The shares for this month would add up to more than 100 percent."
        if existing is not None:
            existing.update({k: row[k] for k in ("RevenueSharePercent", "EffectiveFrom", "EffectiveUntil", "CustomerAwsAccountId")})
            existing["Status"] = row.get("Status", existing["Status"])
        else:
            applied.append({"RevenueAttributionAllocationId": f"alloc-{pc._next():013d}", "RevenueAttributionIdentifier": aid,
                            "EntityType": row["EntityType"], "EntityIdentifier": row["EntityIdentifier"],
                            "CustomerAwsAccountId": row["CustomerAwsAccountId"], "RevenueSharePercent": row["RevenueSharePercent"],
                            "EffectiveFrom": row["EffectiveFrom"], "EffectiveUntil": row["EffectiveUntil"], "Status": "ACTIVE"})
        return None

    def get_revenue_attribution_allocations_task(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "GetRevenueAttributionAllocationsTask")
        task = self.pc.tasks.get(kw["RevenueAttributionIdentifier"])
        if task is None:
            raise client_error("ResourceNotFoundException", "No task.", "GetRevenueAttributionAllocationsTask", status=404)
        if task["polls_left"] > 0:
            task["polls_left"] -= 1
            shown = {k: v for k, v in task["final"].items() if k not in ("ErrorDetailList", "EndedAt")}
            shown["Status"] = "IN_PROGRESS"
            return self._ok(shown)
        return self._ok(task["final"])

    def list_revenue_attribution_allocations(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "ListRevenueAttributionAllocations")
        items = list(self.pc.allocations.get(kw["RevenueAttributionIdentifier"], []))
        if kw.get("StatusFilter"):
            items = [a for a in items if a["Status"] == kw["StatusFilter"]]
        if kw.get("AfterEffectiveFrom"):
            items = [a for a in items if a["EffectiveFrom"] >= kw["AfterEffectiveFrom"]]
        if kw.get("BeforeEffectiveFrom"):
            items = [a for a in items if a["EffectiveFrom"] <= kw["BeforeEffectiveFrom"]]
        items.sort(key=lambda a: a["EffectiveFrom"])
        return {**_page(copy.deepcopy(items), kw, "RevenueAttributionAllocationSummaries", 500), "ResponseMetadata": {"HTTPStatusCode": 200}}


class _Benefits(_Base):
    def list_benefits(self, **kw):
        return {**_page(copy.deepcopy(self.pc.benefits), kw, "BenefitSummaries"), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def list_benefit_applications(self, **kw):
        items = self.pc.benefit_applications
        if kw.get("Status"):
            items = [i for i in items if i.get("Status") in kw["Status"]]
        return {**_page(copy.deepcopy(items), kw, "BenefitApplicationSummaries"), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def list_benefit_allocations(self, **kw):
        return {**_page(copy.deepcopy(self.pc.benefit_allocations), kw, "BenefitAllocationSummaries"),
                "ResponseMetadata": {"HTTPStatusCode": 200}}


class _Account(_Base):
    def list_partners(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "ListPartners")  # source: probe P1 (the AWS catalog is refused)
        items = [{k: p[k] for k in ("Catalog", "Arn", "Id", "LegalName", "CreatedAt")} for p in self.pc.partners]
        return {**_page(items, kw, "PartnerSummaryList"), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def create_partner(self, **kw):
        self.pc._need_sandbox(kw["Catalog"], "CreatePartner")
        pid = f"partner-{self.pc._next()}"
        record = {"Catalog": "Sandbox", "Id": pid, "Arn": f"arn:aws:partnercentral:us-east-1:{self.pc.account}:catalog/Sandbox/partner/{pid}",
                  "LegalName": kw["LegalName"], "CreatedAt": self.pc._stamp(), "EmailVerificationCode": kw["EmailVerificationCode"],
                  "AllianceLeadContact": copy.deepcopy(kw["AllianceLeadContact"])}
        self.pc.partners.append(record)
        self.pc._partner_created = self.pc.clock()
        return self._ok({k: record[k] for k in ("Catalog", "Arn", "Id", "LegalName", "CreatedAt")})


class _S3(_Base):
    def put_object(self, **kw):
        version = uuid.uuid4().hex
        self.pc.s3_objects.append({"Bucket": kw["Bucket"], "Key": kw["Key"], "Body": kw["Body"], "VersionId": version})
        return {"ETag": '"x"', "VersionId": version, "ResponseMetadata": {"HTTPStatusCode": 200}}


class _Sts(_Base):
    def get_caller_identity(self):
        return {"Account": self.pc.account, "UserId": "AIDAFAKE", "Arn": f"arn:aws:iam::{self.pc.account}:user/fake",
                "ResponseMetadata": {"HTTPStatusCode": 200}}


class FakeAgent:
    """Plays scripted agent turns in order. Each turn is a raw `result` as the agent door sends it."""

    def __init__(self, turns: list[dict]):
        self.turns = list(turns)
        self.calls: list[dict] = []

    def send_message(self, content, session_id=None, catalog=None, on_event=None) -> AgentTurn:
        self.calls.append({"content": content, "session_id": session_id, "catalog": catalog})
        assert self.turns, "The fake agent has no more scripted turns."
        return parse_turn(self.turns.pop(0))

    @staticmethod
    def _wrap(inner: dict) -> dict:
        return {"content": [{"type": "text", "text": json.dumps(inner)}], "isError": False}

    @staticmethod
    def complete_result(text: str, session_id: str = SAMPLE_SESSION) -> dict:
        return FakeAgent._wrap({"role": "assistant", "status": "complete", "sessionId": session_id,
                                "content": [{"type": "ASSISTANT_RESPONSE", "content": {"text": text}}]})

    @staticmethod
    def approval_result(style: str, tool_use_id: str, session_id: str = SAMPLE_SESSION) -> dict:
        """style: camel and snake are the guide's and a rival's shapes. real is the shape probe P5 saw."""
        params = {"payload": {"Identifier": "O1", "LifeCycle": {"NextSteps": "Ring the buyer."}}}
        name = "update_opportunity_enhanced"
        if style == "camel":
            block = {"type": "tool_approval_request", "toolUseId": tool_use_id, "toolName": name, "parameters": params}
            return {"content": [{"type": "text", "text": "I need your approval."}, block], "sessionId": session_id,
                    "status": "requires_approval"}
        if style == "snake":
            block = {"type": "tool_approval_request", "tool_use_id": tool_use_id, "tool_name": name, "input": params}
            return {"content": [block], "sessionId": session_id, "status": "requires_approval"}
        if style == "real":
            request = {"tool_use_id": tool_use_id, "tool_name": name, "input": params, "tool_description": "Tool: " + name}
            return FakeAgent._wrap({"role": "assistant", "status": "requires_approval", "sessionId": session_id,
                                    "content": [{"type": "tool_approval_request", "content": {"text": json.dumps(request)}}]})
        raise ValueError("style must be camel, snake or real")

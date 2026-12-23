"""Sample request bodies and helpers shared by the kit tests."""
import copy

LAUNCH_FIELDS = {"CustomerUseCase": "AI Machine Learning and Analytics",
                 "SalesActivities": ["Initialized discussions with customer"]}


def create_body(company="Acme Loom (fictional)", stage="Prospect", **life):
    body = {
        "PartnerOpportunityIdentifier": f"sbw:test:{company[:20]}",
        "Origin": "Partner Referral",
        "OpportunityType": "Net New Business",
        "PrimaryNeedsFromAws": ["Co-Sell - Technical Consultation"],
        "Customer": {"Account": {"CompanyName": company, "WebsiteUrl": "https://example.com",
                                 "Industry": "Professional Services",
                                 "Address": {"CountryCode": "US", "StateOrRegion": "Texas"}}},
        "Project": {"Title": "Order desk", "DeliveryModels": ["SaaS or PaaS"],
                    "CustomerBusinessProblem": "The buyer re-keys orders by hand and loses a day each week to it.",
                    "ExpectedCustomerSpend": [{"Amount": "1000.00", "CurrencyCode": "USD",
                                               "Frequency": "Monthly", "TargetCompany": "AWS"}],
                    **LAUNCH_FIELDS},
        "LifeCycle": {"Stage": stage, "TargetCloseDate": "2027-03-31", "NextSteps": "Call.", **life},
    }
    return copy.deepcopy(body)


def launched(fake, name="Launch Co (fictional)"):
    """Make one Launched opportunity in the fake, through the client calls. Returns its id."""
    import uuid
    from pckit.selling import to_update_body
    sel = fake.client("partnercentral-selling")
    body = create_body(name)
    body["PartnerOpportunityIdentifier"] = f"sbw:test:{uuid.uuid4().hex[:12]}"
    made = sel.create_opportunity(Catalog="Sandbox", ClientToken=str(uuid.uuid4()), **body)
    oid = made["Id"]
    sel.associate_opportunity(Catalog="Sandbox", OpportunityIdentifier=oid, RelatedEntityType="Solutions",
                              RelatedEntityIdentifier="S-1000001")
    sel.start_engagement_from_opportunity_task(Catalog="Sandbox", ClientToken=str(uuid.uuid4()), Identifier=oid,
                                               AwsSubmission={"InvolvementType": "Co-Sell", "Visibility": "Full"})
    for change in ({"ReviewStatus": "Approved"}, {"Stage": "Launched"}):
        body = to_update_body(sel.get_opportunity(Catalog="Sandbox", Identifier=oid))
        body["LifeCycle"].update(change)
        sel.update_opportunity(**body)
    return oid


def row(entity, percent="40.00", year=2026, month=12, action="CREATE", account="123456789012", allocation_id=None):
    import calendar
    last = calendar.monthrange(year, month)[1]
    r = {"Action": action, "EntityType": "OPPORTUNITY", "EntityIdentifier": entity, "CustomerAwsAccountId": account,
         "RevenueSharePercent": percent, "EffectiveFrom": f"{year:04d}-{month:02d}-01",
         "EffectiveUntil": f"{year:04d}-{month:02d}-{last:02d}"}
    if allocation_id:
        r["RevenueAttributionAllocationId"] = allocation_id
    return r


def start(fake, attribution, rows, revision=None):
    import uuid
    rev = fake.client("partnercentral-revenue-measurement")
    if revision is None:
        revision = rev.get_revenue_attribution(Catalog="Sandbox", Identifier=attribution)["Revision"]
    rev.start_revenue_attribution_allocations_task(
        Catalog="Sandbox", RevenueAttributionIdentifier=attribution, RevenueAttributionRevision=revision,
        ClientToken=str(uuid.uuid4()), Description="test", RevenueShareAllocations=rows)
    return rev.get_revenue_attribution_allocations_task(Catalog="Sandbox", RevenueAttributionIdentifier=attribution)


def new_attribution(fake, name="Suite (fictional)"):
    import uuid
    rev = fake.client("partnercentral-revenue-measurement")
    return rev.create_revenue_attribution(Catalog="Sandbox", ClientToken=str(uuid.uuid4()), Name=name,
                                          TenancyModel="MULTI_TENANT")["Id"]

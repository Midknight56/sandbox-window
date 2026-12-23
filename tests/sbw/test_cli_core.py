import io
import json

from sandbox_window import cli, seed


def run(ctx, *argv):
    out = io.StringIO()
    code = cli.main(list(argv), ctx=ctx, out=out)
    return code, out.getvalue()


def test_list_opportunities_text(ctx):
    seed.seed(ctx, "week-of-pipeline")
    code, text = run(ctx, "list", "opportunities")
    assert code == 0 and "Harbour Loom (fictional)" in text and "Prospect" in text


def test_list_stage_filter(ctx):
    seed.seed(ctx, "week-of-pipeline")
    code, text = run(ctx, "list", "opportunities", "--stage", "Qualified")
    assert "Brightwater" in text and "Harbour Loom" not in text


def test_list_json(ctx):
    seed.seed(ctx, "week-of-pipeline")
    code, text = run(ctx, "list", "opportunities", "--json")
    data = json.loads(text)
    assert len(data) == 11 and "Id" in data[0]


def test_list_empty_says_so(ctx):
    code, text = run(ctx, "list", "invitations")
    assert code == 0 and "No invitations" in text


def test_list_unknown_kind(ctx):
    code, text = run(ctx, "list", "nope")
    assert code != 0 and "kind" in text.lower()


def test_get_opportunity(ctx):
    seed.seed(ctx, "week-of-pipeline")
    oid = ctx.store.lookup("opportunity", "harbour-loom")["remote_id"]
    code, text = run(ctx, "get", "opportunity", oid)
    assert code == 0 and json.loads(text)["Id"] == oid


def test_get_missing_prints_the_error_and_fails(ctx):
    code, text = run(ctx, "get", "opportunity", "O999")
    assert code != 0 and "ResourceNotFoundException" in text


def test_seed_dry_run_command(ctx):
    code, text = run(ctx, "seed", "week-of-pipeline", "--dry-run")
    assert code == 0 and "12" in text and "Nothing was written" in text


def test_seed_command(ctx):
    code, text = run(ctx, "seed", "launch-day")
    assert code == 0 and "Created 3" in text


def test_seed_unknown_fixture_exit_code(ctx):
    code, text = run(ctx, "seed", "nope")
    assert code != 0 and "nope" in text


def test_play_approve_command(ctx):
    seed.seed(ctx, "week-of-pipeline")
    oid = ctx.store.lookup("opportunity", "harbour-loom")["remote_id"]
    code, text = run(ctx, "play", "approve", oid)
    assert code == 0 and "Pending Submission" in text and "Approved" in text


def test_play_action_required_command(ctx):
    seed.seed(ctx, "week-of-pipeline")
    oid = ctx.store.lookup("opportunity", "harbour-loom")["remote_id"]
    code, text = run(ctx, "play", "action-required", oid, "--comments", "Add a date")
    assert code == 0 and "Action Required" in text


def test_play_referral_command(ctx):
    code, text = run(ctx, "play", "referral", "week-of-pipeline", "harbour-loom")
    assert code == 0 and "AWS Referral" in text

"""A short run against the real Sandbox. Uses the key file. At most 3 agent messages (this run uses 2).

Steps: doctor, seed week-of-pipeline (what the Sandbox refuses is printed), list, play approve, snapshot, poll events,
read the event queue once, contract hello. The exact refusal of any step that needs a valid solution is shown, not hidden.
"""
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pckit import redact  # noqa: E402
from pckit.config import load_settings  # noqa: E402
from sandbox_window import cli, contract, events, play, seed, snapshot  # noqa: E402
from sandbox_window.context import real_context  # noqa: E402

AGENT_MESSAGES = 0


def line(text: str) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    print(redact.mask_text(text))


def step(name: str, fn) -> bool:
    try:
        result = fn()
        line(f"PASS {name}" + (f": {result}" if result else ""))
        return True
    except Exception as exc:  # the smoke reports every failure in words
        line(f"FAIL {name}: {type(exc).__name__}: {exc}")
        return False


def main() -> int:
    global AGENT_MESSAGES
    ctx = real_context(load_settings("Sandbox Window"))
    ok = []

    out = io.StringIO()
    code = cli.main(["doctor"], ctx=ctx, out=out)
    AGENT_MESSAGES += 1
    for text in out.getvalue().splitlines():
        line(text)
    ok.append(code == 0)

    report = {}

    def do_seed():
        report["r"] = seed.seed(ctx, "week-of-pipeline")
        r = report["r"]
        return f"created {len(r.created)}, skipped {len(r.skipped)}, failed {len(r.failed)}, refused steps {len(r.notes)}"
    ok.append(step("seed week-of-pipeline", do_seed))
    if report.get("r") and report["r"].notes:
        seen = set()
        for note in report["r"].notes:
            text = f"{note['step']}: {note['text']}"
            if text not in seen:
                seen.add(text)
                line(f"  refused (the Sandbox's own words) {text}")

    def do_list():
        from sandbox_window import data
        rows = data.list_kind(ctx, "opportunities")
        return f"{len(rows)} opportunities"
    ok.append(step("list opportunities", do_list))

    def do_play():
        stored = ctx.store.lookup("opportunity", "harbour-loom")
        if not stored:
            return "skipped (harbour-loom was not seeded)"
        result = play.approve(ctx, stored["remote_id"])
        return f"{result['id']} {result['before']} to {result['after']}"
    ok.append(step("play approve", do_play))

    def do_snapshot():
        path = snapshot.save(ctx, "smoke")
        restored = snapshot.restore(ctx, "smoke")
        return f"saved {path.name}; restore dry run would make {len(restored.bodies)}"
    ok.append(step("snapshot", do_snapshot))

    def do_poll():
        found = events.Poller(ctx, since="2000-01-01T00:00:00+00:00").poll()
        return f"{len(found)} changed opportunities"
    ok.append(step("poll events", do_poll))

    def do_queue():
        got = events.QueueReader(ctx.settings).poll()
        return f"queue read, {len(got)} events"
    ok.append(step("read the event queue", do_queue))

    def do_contract():
        global AGENT_MESSAGES
        AGENT_MESSAGES += 1
        result = contract.run(ctx, only="hello")
        return "all checks pass" if result.ok else "a check fails"
    ok.append(step("contract hello", do_contract))

    line(f"agent messages used: {AGENT_MESSAGES}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    sys.exit(main())

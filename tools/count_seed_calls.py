"""Count the API calls one `sbw seed week-of-pipeline` replaces, on the in memory Sandbox (a stand in that follows the real rules).

Usage: python tools/count_seed_calls.py
A fresh Sandbox with one valid solution, one seed run, every client call counted by name. Nothing is sent to AWS.
"""
import collections
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pckit import clock, config  # noqa: E402
from pckit.fake import FakePartnerCentral  # noqa: E402
from sandbox_window import context, seed  # noqa: E402


class Counting:
    """Wraps a fake client: counts each operation that is called."""
    def __init__(self, inner, counts, service):
        self._inner, self._counts, self._service = inner, counts, service

    def __getattr__(self, name):
        attr = getattr(self._inner, name)
        if not callable(attr):
            return attr

        def call(*a, **kw):
            self._counts[f"{self._service}.{name}"] += 1
            return attr(*a, **kw)
        return call


def main() -> int:
    counts: collections.Counter = collections.Counter()
    settings = config.Settings(key_file=None, profile=None, data_dir=Path(tempfile.mkdtemp(prefix="seedcount-")), source_product="Sandbox Window")
    fake = FakePartnerCentral(clock=clock.utcnow)
    fake.add_solution("S-1234567")
    ctx = context.fake_context(settings, fake, now=clock.utcnow)
    ctx._selling = Counting(ctx._selling, counts, "selling")
    report = seed.seed(ctx, "week-of-pipeline")
    writes = {k: v for k, v in counts.items() if k.split(".")[1] in ("create_opportunity", "update_opportunity", "associate_opportunity",
                                                                    "start_engagement_from_opportunity_task")}
    print(f"made {len(report.created)} deals, failed {len(report.failed)}")
    for k, v in sorted(counts.items()):
        print(f"  {k}: {v}")
    print("calls in all:", sum(counts.values()), "| calls that write:", sum(writes.values()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

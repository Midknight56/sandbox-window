import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for sub in ("src", "probes"):
    path = str(ROOT / sub)
    if path not in sys.path:
        sys.path.insert(0, path)


START = datetime(2026, 12, 22, 12, 0, 0, tzinfo=timezone.utc)


class Now:
    """A clock the test moves by hand."""

    def __init__(self, start=START):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, **kw):
        self.t = self.t + timedelta(**kw)


@pytest.fixture
def now():
    return Now()

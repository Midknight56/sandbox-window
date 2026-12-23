"""One object that holds everything a command, a page or a tool needs: settings, clients, store."""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from pckit import aws, clock
from pckit.approvals import ApprovalStore
from pckit.cassette import Cassette
from pckit.config import Settings

from .gate import WriteGate
from .store import Store

RECORD_FILE = "record.json"


class Context:
    def __init__(self, settings: Settings, selling: Any = None, revenue: Any = None, benefits: Any = None,
                 account: Any = None, agent: Any = None, s3: Any = None, sts: Any = None, now: Callable[[], datetime] = clock.utcnow,
                 sleep: Callable[[float], None] = time.sleep, gate: WriteGate | None = None, backend: Any = None):
        self.settings = settings
        self._selling, self._revenue, self._benefits, self._account, self._agent = selling, revenue, benefits, account, agent
        self._s3, self._sts = s3, sts
        self.now, self.sleep, self.backend = now, sleep, backend
        self.gate = gate or WriteGate()
        self.store = Store(settings.data_dir)
        self.approvals = ApprovalStore(settings.data_dir, now=now)

    def _client(self, attr: str, service: str):
        if getattr(self, attr) is None:
            setattr(self, attr, aws.client(self.settings, service))
        return getattr(self, attr)

    @property
    def selling(self):
        return self._client("_selling", "partnercentral-selling")

    @property
    def revenue(self):
        return self._client("_revenue", "partnercentral-revenue-measurement")

    @property
    def benefits(self):
        return self._client("_benefits", "partnercentral-benefits")

    @property
    def account(self):
        return self._client("_account", "partnercentral-account")

    @property
    def s3(self):
        return self._client("_s3", "s3")

    @property
    def sts(self):
        return self._client("_sts", "sts")

    def account_number(self) -> str:
        """The AWS account number of the key. Read when needed, never stored."""
        return self.backend.account if self.backend is not None else aws.account_id(self.settings)

    @property
    def agent(self):
        if self._agent is None:
            from pckit.mcp_client import McpClient
            self._agent = McpClient(self.settings, cassette=self.recording_cassette())
        return self._agent

    # ---- recording agent sessions (`sbw record on <name>`)
    @property
    def sessions_dir(self) -> Path:
        return self.settings.data_dir / "sessions"

    def recording_name(self) -> str | None:
        path = self.settings.data_dir / RECORD_FILE
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8")).get("name")
        return None

    def set_recording(self, name: str | None) -> None:
        path = self.settings.data_dir / RECORD_FILE
        if name:
            path.write_text(json.dumps({"name": name}), encoding="utf-8")
        elif path.exists():
            path.unlink()

    def recording_cassette(self) -> Cassette | None:
        name = self.recording_name()
        if not name:
            return None
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        return Cassette(self.sessions_dir / f"{name}.jsonl", "record")


def real_context(settings: Settings) -> Context:
    return Context(settings)


def fake_context(settings: Settings, fake: Any, agent: Any = None, now: Callable[[], datetime] = clock.utcnow,
                 gate: WriteGate | None = None) -> Context:
    """A context on the in memory stand in. No waits."""
    return Context(settings,
                   selling=fake.client("partnercentral-selling"), revenue=fake.client("partnercentral-revenue-measurement"),
                   benefits=fake.client("partnercentral-benefits"), account=fake.client("partnercentral-account"),
                   s3=fake.client("s3"), sts=fake.client("sts"), agent=agent, now=now, sleep=lambda s: None, gate=gate or WriteGate(min_interval=0), backend=fake)

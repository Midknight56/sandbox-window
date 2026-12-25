"""A person approves or rejects what the agent wants to write. The store keeps each request."""
from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import clock
from .agent_reply import AgentTurn
from .errors import ApprovalExpired, PcError

DECISIONS = ("approve", "reject", "override")
STATES = {"approve": "approved", "reject": "rejected", "override": "overridden"}
SESSION_LIFETIME = timedelta(hours=48)
_SCHEMA = """CREATE TABLE IF NOT EXISTS approvals(
  id TEXT PRIMARY KEY, created_utc TEXT, app TEXT, subject TEXT, session_id TEXT, session_created_utc TEXT,
  tool_use_id TEXT, tool_name TEXT, parameters_json TEXT, summary_json TEXT, state TEXT,
  decided_by TEXT, decided_utc TEXT, message TEXT)"""


def approval_block(tool_use_id: str, decision: str, message: str | None) -> dict:
    if decision not in DECISIONS:
        raise ValueError(f"decision must be one of {DECISIONS}")
    if decision == "override" and not message:
        raise ValueError("An override needs a message.")
    block = {"type": "tool_approval_response", "toolUseId": tool_use_id, "decision": decision}
    if message:
        block["message"] = message
    return block


class ApprovalStore:
    def __init__(self, data_dir: Path | str, now: Callable[[], datetime] = clock.utcnow):
        self.path = Path(data_dir) / "approvals.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.now = now
        with self._db() as db:
            db.execute(_SCHEMA)

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """A connection that commits and is closed at the end (a plain `with` leaves it open)."""
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _row(row: sqlite3.Row) -> dict:
        data = dict(row)
        data["parameters"] = json.loads(data.pop("parameters_json") or "{}")
        data["summary"] = json.loads(data.pop("summary_json") or "{}")
        return data

    def add(self, turn: AgentTurn, app: str, subject: str, summary: dict,
            session_created_utc: datetime | None = None) -> list[str]:
        """Store each approval request of a turn as pending. Returns the new ids."""
        now = self.now()
        ids = []
        with self._db() as db:
            for request in turn.approvals:
                aid = uuid.uuid4().hex
                db.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           (aid, now.isoformat(), app, subject, turn.session_id,
                            (session_created_utc or now).isoformat(), request.tool_use_id, request.tool_name,
                            json.dumps(request.parameters), json.dumps(summary), "pending", None, None, None))
                ids.append(aid)
        return ids

    def get(self, approval_id: str) -> dict:
        with self._db() as db:
            row = db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        if row is None:
            raise KeyError(approval_id)
        return self._row(row)

    def pending(self, app: str) -> list[dict]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM approvals WHERE app=? AND state='pending' ORDER BY created_utc, rowid", (app,)).fetchall()
        return [self._row(r) for r in rows]

    def _set(self, approval_id: str, **fields: Any) -> None:
        names = ", ".join(f"{k}=?" for k in fields)
        with self._db() as db:
            db.execute(f"UPDATE approvals SET {names} WHERE id=?", (*fields.values(), approval_id))

    def decide(self, mcp: Any, approval_id: str, decision: str, by: str, message: str | None = None) -> AgentTurn:
        """Send the person's decision in the same session. `by` names who decided."""
        if not by or not by.strip():
            raise ValueError("Say who decided. The name cannot be empty.")
        row = self.get(approval_id)
        if row["state"] != "pending":
            raise PcError("already_decided", f"This approval is already {row['state']}.")
        block = approval_block(row["tool_use_id"], decision, message)
        now = self.now()
        if now - datetime.fromisoformat(row["session_created_utc"]) > SESSION_LIFETIME:
            self._set(approval_id, state="expired")
            raise ApprovalExpired("The agent session is older than 48 hours. Start a new request.")
        turn = mcp.send_message([block], session_id=row["session_id"])
        self._set(approval_id, state=STATES[decision], decided_by=by, decided_utc=now.isoformat(), message=message)
        if turn.approvals:
            self.add(turn, row["app"], row["subject"], row["summary"],
                     session_created_utc=datetime.fromisoformat(row["session_created_utc"]))
        return turn

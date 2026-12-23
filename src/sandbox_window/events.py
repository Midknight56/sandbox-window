"""What changed in the Sandbox: a queue reader (needs a queue) and a poller (needs nothing)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from pckit import aws, selling
from pckit.config import Settings

from .context import Context

QUEUE_NAME = "pc-sandbox-events"


@dataclass
class Event:
    utc: str
    detail_type: str
    catalog: str
    identifier: str
    raw: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


_ID_KEYS = ("identifier", "resourceId", "id", "engagementId")   # seen on the real queue, in this order of use


def _find(node: Any, key: str) -> str:
    if isinstance(node, dict):
        if isinstance(node.get(key), str):
            return node[key]
        for value in node.values():
            found = _find(value, key)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find(value, key)
            if found:
                return found
    return ""


def _find_identifier(node: Any) -> str:
    """The id an event is about: an opportunity `identifier`, a `resourceId`, then an `id` or `engagementId`."""
    for key in _ID_KEYS:
        found = _find(node, key)
        if found:
            return found
    return ""


class QueueReader:
    """Reads the event queue. Written and tested on a stand in. Not run live until the operator says yes."""

    def __init__(self, settings: Settings, queue_name: str = QUEUE_NAME, sqs: Any = None):
        self.settings, self.queue_name = settings, queue_name
        self._sqs = sqs
        self._url: str | None = None

    @property
    def sqs(self):
        if self._sqs is None:
            self._sqs = aws.client(self.settings, "sqs")
        return self._sqs

    def poll(self) -> list[Event]:
        if self._url is None:
            self._url = self.sqs.get_queue_url(QueueName=self.queue_name)["QueueUrl"]
        got = self.sqs.receive_message(QueueUrl=self._url, MaxNumberOfMessages=10, WaitTimeSeconds=10)
        out: list[Event] = []
        for message in got.get("Messages", []):
            try:
                body = json.loads(message["Body"])
                detail = body["detail"]
                if not isinstance(detail, dict):
                    raise ValueError("detail is not an object")
                event = Event(utc=body.get("time", ""), detail_type=body["detail-type"],
                              catalog=detail.get("catalog", ""), identifier=_find_identifier(detail), raw=body)
            except (ValueError, KeyError, TypeError):
                continue                      # not an event we know: leave it in the queue
            self.sqs.delete_message(QueueUrl=self._url, ReceiptHandle=message["ReceiptHandle"])
            if event.catalog == "Sandbox":
                out.append(event)
        return out


class Poller:
    """Asks for opportunities changed since the last look. Same Event shape as the queue."""

    def __init__(self, ctx: Context, since: str | None = None):
        self.ctx = ctx
        self.last = since or ctx.now().isoformat()

    def poll(self) -> list[Event]:
        out, newest = [], self.last
        for record in selling.list_opportunities(self.ctx.settings, after_modified=self.last, client=self.ctx.selling):
            stamp = record["LastModifiedDate"]
            stamp = stamp.isoformat() if isinstance(stamp, datetime) else str(stamp)
            out.append(Event(utc=stamp, detail_type="Opportunity Updated (polled)", catalog=self.ctx.settings.catalog,
                             identifier=record["Id"], raw={"stage": record.get("LifeCycle", {}).get("Stage")}))
            newest = max(newest, stamp)
        self.last = newest
        out.sort(key=lambda e: e.utc)
        return out


def source(ctx: Context, sqs: Any = None) -> QueueReader | Poller:
    """The queue when it exists, else the poller."""
    try:
        client = sqs if sqs is not None else aws.client(ctx.settings, "sqs")
        client.get_queue_url(QueueName=QUEUE_NAME)
        return QueueReader(ctx.settings, sqs=client)
    except Exception:
        return Poller(ctx)


def collect(ctx: Context, reader: QueueReader | Poller) -> list[Event]:
    events = reader.poll()
    for event in events:
        ctx.store.add_event(event.as_dict())
    return events

"""Record calls to a JSON Lines file and play them back with no network."""
from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError

from . import redact

MODES = ("record", "replay", "off")


def _plain(obj: Any) -> Any:
    return json.loads(json.dumps(obj, default=str))


class Cassette:
    """One call a line: seq, utc, kind (api or mcp), service, operation, request, response."""

    def __init__(self, path: Path | str, mode: str):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        self.path, self.mode = Path(path), mode
        self.ids = redact.IdMap(self.path.with_name(self.path.stem + ".ids.json"))
        self._lock = threading.Lock()
        self._lines = self._load() if self.path.exists() else []
        self._used: set[int] = set()

    def _load(self) -> list[dict]:
        return [json.loads(l) for l in self.path.read_text(encoding="utf-8").splitlines() if l.strip()]

    def _scrub(self, obj: Any) -> Any:
        return redact.scrub(_plain(obj), self.ids)

    @staticmethod
    def _hash(request: Any) -> str:
        return hashlib.sha256(json.dumps(request, sort_keys=True).encode("utf-8")).hexdigest()

    def record(self, kind: str, service: str, operation: str, request: Any, response: Any) -> None:
        if self.mode != "record":
            return
        with self._lock:
            line = {"seq": len(self._lines) + 1, "utc": datetime.now(timezone.utc).isoformat(), "kind": kind,
                    "service": service, "operation": operation, "request": self._scrub(request),
                    "response": self._scrub(response)}
            self._lines.append(line)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")
            self.ids.save()

    def replay(self, kind: str, service: str, operation: str, request: Any) -> Any:
        wanted = self._hash(self._scrub(request))
        matches = [i for i, l in enumerate(self._lines)
                   if (l["kind"], l["service"], l["operation"]) == (kind, service, operation)
                   and self._hash(l["request"]) == wanted]
        if not matches:
            raise KeyError(f"No recorded call: kind={kind} service={service} operation={operation} request={self._scrub(request)}")
        fresh = [i for i in matches if i not in self._used]
        pick = fresh[0] if fresh else matches[-1]
        self._used.add(pick)
        return self._lines[pick]["response"]

    def wrap(self, client: Any, service: str) -> Any:
        return _Proxy(self, client, service)


class _Proxy:
    def __init__(self, cassette: Cassette, client: Any, service: str):
        self._cassette, self._client, self._service = cassette, client, service

    def __getattr__(self, name: str):
        target = getattr(self._client, name)
        if self._cassette.mode == "off" or not callable(target) or name.startswith("_"):
            return target
        cassette, service = self._cassette, self._service

        def call(**kwargs):
            if cassette.mode == "replay":
                stored = cassette.replay("api", service, name, kwargs)
                if stored.get("ok"):
                    return stored["response"]
                raise ClientError(stored["error_response"], name)
            try:
                response = target(**kwargs)
            except ClientError as exc:
                cassette.record("api", service, name, kwargs, {"ok": False, "error_response": exc.response})
                raise
            cassette.record("api", service, name, kwargs, {"ok": True, "response": response})
            return response

        return call

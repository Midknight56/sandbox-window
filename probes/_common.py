"""Shared helpers for the probe scripts. Each probe runs alone and writes one file in probes/out."""
from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from botocore.exceptions import ClientError

from pckit import redact

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT_DIR = HERE / "out"
RESULTS_FILE = REPO / "docs" / "PROBE-RESULTS.md"
REGION = "us-east-1"
SANDBOX = "Sandbox"
AGENT_GAP_SECONDS = 35
VERDICTS = ("PASS", "FAIL", "UNKNOWN")


class KeyFileError(RuntimeError):
    """The key file is missing or incomplete. The text never holds a key."""


@dataclass(frozen=True)
class KeyFile:
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)
    region: str = REGION
    user: str = ""


def mask(text: str) -> str:
    """Replace every 12 digit run with the first 4 digits, four dots and the last 4 digits."""
    return redact.mask_text(text)


def scrub(obj: Any) -> Any:
    """A copy with 12 digit runs masked and credential fields removed."""
    if isinstance(obj, str):
        return mask(redact.strip_signing(obj))
    if isinstance(obj, dict):
        return {k: (redact.REMOVED if redact.is_secret_key(k) else scrub(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub(v) for v in obj]
    return obj


def utc_stamp(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return now.strftime("%Y%m%dT%H%M%SZ")


def _plain(obj: Any) -> Any:
    """Make boto responses JSON friendly."""
    return json.loads(json.dumps(obj, default=str))


def save(name: str, data: Any, out_dir: Path | None = None, now: datetime | None = None) -> Path:
    """Write `<name>-<UTC stamp>.json` into the out folder. The text is masked first."""
    out_dir = Path(out_dir) if out_dir else OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}-{utc_stamp(now)}.json"
    path.write_text(json.dumps(scrub(_plain(data)), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load_key(path: Path | str | None = None) -> KeyFile:
    """Read the key file. Errors name the file or the missing field, never a value."""
    named = path or os.environ.get("PCKIT_KEY_FILE")
    if not named:
        raise KeyFileError("No key file is named. Set PCKIT_KEY_FILE to a JSON file with aws_access_key_id and aws_secret_access_key.")
    path = Path(named)
    if not path.exists():
        raise KeyFileError(f"Key file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise KeyFileError(f"Key file cannot be read as JSON: {path} ({type(exc).__name__})") from None
    missing = [n for n in ("aws_access_key_id", "aws_secret_access_key") if not data.get(n)]
    if missing:
        raise KeyFileError(f"Key file {path} lacks: {', '.join(missing)}")
    return KeyFile(access_key_id=data["aws_access_key_id"], secret_access_key=data["aws_secret_access_key"],
                   region=data.get("region") or REGION, user=data.get("user", ""))


def load_session(path: Path | str | None = None):
    import boto3
    key = load_key(path)
    return boto3.Session(aws_access_key_id=key.access_key_id, aws_secret_access_key=key.secret_access_key,
                         region_name=key.region)


def load_fact(probe: str, name: str, out_dir: Path | None = None) -> Any:
    """Read a fact that an earlier run of a probe saved. Newest file wins."""
    out_dir = Path(out_dir) if out_dir else OUT_DIR
    for path in sorted(out_dir.glob(f"{probe}-*.json"), reverse=True):
        facts = json.loads(path.read_text(encoding="utf-8")).get("facts", {})
        if name in facts:
            return facts[name]
    raise LookupError(f"No saved fact {name!r} from probe {probe}. Run that probe first.")


def call(fn: Callable, **kwargs) -> dict:
    """Run one AWS call. Always returns a dict: ok, response or error, http_status."""
    try:
        response = fn(**kwargs)
    except ClientError as exc:
        err = exc.response.get("Error", {})
        return {"ok": False, "http_status": exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode"),
                "error": {"code": err.get("Code"), "message": err.get("Message"), "local": False,
                          "response": {k: v for k, v in exc.response.items() if k not in ("ResponseMetadata", "Error")}}}
    except Exception as exc:  # local failures, such as a refused parameter
        return {"ok": False, "http_status": None,
                "error": {"code": type(exc).__name__, "message": str(exc), "local": True, "response": {}}}
    status = (response or {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
    return {"ok": True, "http_status": status, "response": response}


def assert_sandbox_write(catalog: str) -> None:
    """Every probe write goes through this. Only the Sandbox catalog passes."""
    if catalog != SANDBOX:
        raise RuntimeError(f"A probe tried to write to catalog {catalog!r}. Only Sandbox is allowed.")


def say(text: str = "") -> None:
    """Print masked text. Safe on a console that cannot show the dot character."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    print(mask(str(text)))


def exit_code(verdict: str) -> int:
    return {"PASS": 0, "FAIL": 1, "UNKNOWN": 2}[verdict]


def agent_pause(seconds: int = AGENT_GAP_SECONDS, sleep: Callable[[float], None] = time.sleep) -> None:
    """The agent allows 2 messages a minute. Wait between messages."""
    say(f"  (waiting {seconds} s before the next agent message)")
    sleep(seconds)


class Probe:
    """Collects the steps of one probe, then writes the out file and the results note."""

    def __init__(self, name: str, title: str, out_dir: Path | None = None,
                 results_file: Path | None = None, now: datetime | None = None):
        self.name, self.title = name, title
        self.out_dir = Path(out_dir) if out_dir else OUT_DIR
        self.results_file = Path(results_file) if results_file else RESULTS_FILE
        self.now = now
        self.steps: list[dict] = []
        self.facts: dict[str, Any] = {}

    def step(self, label: str, request: Any, outcome: Any) -> None:
        self.steps.append({"step": label, "request": request, "outcome": outcome})
        ok = outcome.get("ok") if isinstance(outcome, dict) else None
        say(f"  {label}: {'ok' if ok else 'not ok' if ok is False else 'recorded'}")

    def fact(self, name: str, value: Any) -> None:
        self.facts[name] = value

    def finish(self, verdict: str, decision: str = "", key_lines: list[str] | tuple[str, ...] = ()) -> Path:
        if verdict not in VERDICTS:
            raise ValueError(f"verdict must be one of {VERDICTS}")
        now = self.now or datetime.now(timezone.utc)
        body = {"probe": self.name, "title": self.title, "utc": now.isoformat(), "verdict": verdict,
                "decision": decision, "key_lines": list(key_lines), "facts": self.facts, "steps": self.steps}
        path = save(self.name, body, out_dir=self.out_dir, now=now)
        self._note(verdict, decision, key_lines, now)
        say(f"{self.name} {self.title}: {verdict}")
        for line in key_lines:
            say(f"  {line}")
        say(f"  saved: {path}")
        return path

    def _note(self, verdict: str, decision: str, key_lines, now: datetime) -> None:
        self.results_file.parent.mkdir(parents=True, exist_ok=True)
        if not self.results_file.exists():
            self.results_file.write_text("# Probe results\n\nMasked summaries. Full files are in probes/out (not in git).\n",
                                         encoding="utf-8")
        lines = [f"\n## {self.name} {self.title}", f"\n- Date: {now.strftime('%Y-%m-%d %H:%M')} UTC",
                 f"- Verdict: {verdict}"]
        lines += [f"- {mask(str(k))}" for k in key_lines]
        if decision:
            lines.append(f"- Decision: {mask(decision)}")
        with self.results_file.open("a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")


def make_client(session, service: str):
    """A client in us-east-1 with the retry mode the kit uses."""
    from botocore.config import Config
    return session.client(service, region_name=REGION,
                          config=Config(retries={"mode": "standard", "max_attempts": 5},
                                        user_agent_extra="sandbox-window-probe/0.0.1"))


def need_session(probe: "Probe | None" = None):
    """Load the session or print why not. Returns None when there is no usable key file."""
    try:
        return load_session()
    except KeyFileError as exc:
        say(f"No key file yet: {exc}")
        say("Nothing was called. Run this probe again when the key file exists.")
        return None

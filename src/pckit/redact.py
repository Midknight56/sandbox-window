"""Hide account numbers, emails and credentials before anything is saved or shown."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

MASK_DOTS = "\u2022\u2022\u2022\u2022"
# An account number is 12 digits in a row, or 4-4-4 digits joined by dashes or by spaces. The edges keep dates, opportunity
# ids (O123...), hashes, uuids and money amounts out: no letter, digit, `$` or `.` just before, and no letter, digit or
# decimal part just after. A group followed by another group (a 16 digit card style number) is left alone too.
_BEFORE = r"(?<![0-9A-Za-z$.\-])"
_ACCOUNT = re.compile(_BEFORE + r"\d{12}(?![0-9A-Za-z]|\.\d)")
_GROUPED = re.compile(r"(?<![0-9A-Za-z$.\-])(?<!\d[- ])(\d{4})([- ])(\d{4})\2(\d{4})(?![0-9A-Za-z]|[- .]\d)")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_KEY_ID = re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")
_SIGNING = re.compile(r"(Credential|Signature|SignedHeaders)=[^\s,;\"']+")
_SECRET_WORDS = ("secret", "password", "authorization", "credential", "signature",
                 "securitytoken", "sessiontoken", "accesskey", "apikey")
REMOVED = "<removed>"
FAKE_ACCOUNT_START = 10 ** 11


def mask_account(account: str) -> str:
    """`444455556666` becomes `4444••••6666`."""
    if not re.fullmatch(r"\d{12}", account):
        raise ValueError("An account number has exactly 12 digits.")
    return account[:4] + MASK_DOTS + account[-4:]


def mask_text(text: str) -> str:
    """Mask every account number in the text: 12 digits in a row, or 4-4-4 with dashes or spaces.
    The first 4 and the last 4 digits stay."""
    text = _GROUPED.sub(lambda m: m.group(1) + MASK_DOTS + m.group(4), text)
    return _ACCOUNT.sub(lambda m: mask_account(m.group(0)), text)


def mask_obj(obj: Any) -> Any:
    """A copy of `obj` with every string passed through mask_text. Keys and other values stay."""
    if isinstance(obj, str):
        return mask_text(obj)
    if isinstance(obj, dict):
        return {k: mask_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [mask_obj(v) for v in obj]
    return obj


def is_secret_key(name: Any) -> bool:
    """True when a field name looks like a credential."""
    flat = re.sub(r"[^a-z]", "", str(name).lower())
    return any(word in flat for word in _SECRET_WORDS)


def strip_signing(text: str) -> str:
    text = _SIGNING.sub(lambda m: f"{m.group(1)}={REMOVED}", text)
    return _KEY_ID.sub(REMOVED, text)


class IdMap:
    """Stable fake ids for real ones. Kept in a small JSON file beside a cassette."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path else None
        self.accounts: dict[str, str] = {}
        self.emails: dict[str, str] = {}
        if self.path and self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.accounts = dict(data.get("accounts", {}))
            self.emails = dict(data.get("emails", {}))

    def account(self, real: str) -> str:
        if real not in self.accounts:
            self.accounts[real] = str(FAKE_ACCOUNT_START + len(self.accounts) + 1)
        return self.accounts[real]

    def email(self, real: str) -> str:
        key = real.lower()
        if key not in self.emails:
            self.emails[key] = f"user{len(self.emails) + 1}@example.com"
        return self.emails[key]

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"accounts": self.accounts, "emails": self.emails}, indent=2),
                             encoding="utf-8")


def _scrub_text(text: str, ids: IdMap) -> str:
    text = strip_signing(text)

    def email(match: re.Match) -> str:
        found = match.group(0)
        return found if found.lower().endswith("@example.com") else ids.email(found)

    text = _EMAIL.sub(email, text)
    text = _ACCOUNT.sub(lambda m: ids.account(m.group(0)), text)      # first: a fake id is 12 digits too
    return _GROUPED.sub(lambda m: ids.account(m.group(1) + m.group(3) + m.group(4)), text)


def scrub(obj: Any, ids: IdMap | None = None) -> Any:
    """A copy of `obj` with accounts and emails replaced and credential fields removed."""
    ids = ids if ids is not None else IdMap()
    if isinstance(obj, str):
        return _scrub_text(obj, ids)
    if isinstance(obj, dict):
        return {k: (REMOVED if is_secret_key(k) else scrub(v, ids)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [scrub(v, ids) for v in obj]
    return obj

"""Plain text for service errors, shown on the command line and on screens."""
from __future__ import annotations

import re

from botocore.exceptions import ClientError

from pckit import aws, redact

_TAGS = re.compile(r"<[^>]+>")


def error_text(exc: BaseException) -> str:
    """`Code: message`, with web page tags removed and account numbers masked. The service's own words are kept."""
    if isinstance(exc, ClientError):
        error = exc.response.get("Error", {})
        message = error.get("Message") or exc.response.get("Message") or ""
        return redact.mask_text(_TAGS.sub("", f"{error.get('Code', 'Error')}: {message}").strip())
    return redact.mask_text(_TAGS.sub("", f"{type(exc).__name__}: {exc}").strip())


def is_warmup(exc: BaseException) -> bool:
    """True for the short delay after a new partner is made (probe P2)."""
    return isinstance(exc, ClientError) and (exc.response.get("Reason") == aws.WARMUP_REASON)

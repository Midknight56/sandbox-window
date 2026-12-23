"""The catalog guard. Nothing writes to the live AWS catalog."""
from __future__ import annotations

import os
from collections.abc import Mapping

SANDBOX = "Sandbox"
LIVE = "AWS"
ALLOW_LIVE_READ_ENV = "PCKIT_ALLOW_LIVE_READ"


class LiveCatalogRefused(RuntimeError):
    """A call tried to use the live AWS catalog in a way the kit does not allow."""


def check(catalog: str, write: bool, env: Mapping[str, str] | None = None) -> None:
    """Pass for Sandbox. Refuse every write to AWS. Refuse reads of AWS unless the env says yes."""
    if env is None:
        env = os.environ
    if catalog == SANDBOX:
        return
    if catalog == LIVE:
        if write:
            raise LiveCatalogRefused("Writes to the AWS catalog are never allowed.")
        if env.get(ALLOW_LIVE_READ_ENV) != "yes":
            raise LiveCatalogRefused(
                f"Reads of the AWS catalog are off. Set {ALLOW_LIVE_READ_ENV}=yes to allow a read."
            )
        return
    raise ValueError(f"Unknown catalog {catalog!r}. Use 'Sandbox' or 'AWS'.")

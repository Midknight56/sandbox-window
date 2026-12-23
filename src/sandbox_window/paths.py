"""Where the fixture and contract files live."""
from __future__ import annotations

import os
from pathlib import Path


def home() -> Path:
    """The folder that holds `fixtures` and `contract`. SBW_HOME wins, then the repo root."""
    env = os.environ.get("SBW_HOME")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2]


def fixtures_dir() -> Path:
    return home() / "fixtures"


def contract_dir() -> Path:
    return home() / "contract"

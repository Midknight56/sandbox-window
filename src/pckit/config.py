"""Settings for the kit. Reads the environment. Never reads or logs the key file content."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_KEY_FILE = Path.home() / ".keys" / "partner-sandbox-key.json"
CATALOGS = ("Sandbox", "AWS")


@dataclass(frozen=True)
class Settings:
    key_file: Path | None
    profile: str | None
    data_dir: Path
    source_product: str
    region: str = "us-east-1"
    catalog: str = "Sandbox"
    integrator: str = "Direct"


def load_settings(source_product: str, env: Mapping[str, str] | None = None) -> Settings:
    if env is None:
        env = os.environ
    if not source_product:
        raise ValueError("source_product is needed (the name of the app)")
    catalog = env.get("PCKIT_CATALOG", "Sandbox")
    if catalog not in CATALOGS:
        raise ValueError(f"PCKIT_CATALOG must be one of {CATALOGS}, got {catalog!r}")
    key_env = env.get("PCKIT_KEY_FILE")
    if key_env:
        key_file: Path | None = Path(key_env)
    else:
        key_file = DEFAULT_KEY_FILE if DEFAULT_KEY_FILE.exists() else None
    data_dir = Path(env.get("PCKIT_DATA_DIR", ".pckit"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return Settings(key_file=key_file, profile=env.get("PCKIT_PROFILE") or None, data_dir=data_dir,
                    source_product=source_product, catalog=catalog)

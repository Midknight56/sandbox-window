"""The gate: lint, unit, contract on the fake, end to end, then the live smoke when a key file exists.

    python tools/gate.py            run every step
    python tools/gate.py --only unit
    python tools/gate.py --no-live

The end to end step needs 8 GB of free memory and runs headless.
The live smoke runs only when PCKIT_KEY_FILE names a key file.
Set PCKIT_GATE_WAIT_FOR_GAME=yes to make the whole gate wait while a game runs (a rule for a shared gaming PC).
"""
import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
MIN_FREE_GB = 8

STEPS = [
    {"name": "lint", "cmd": [PY, "-m", "compileall", "-q", "src", "probes", "tests", "tools"]},
    {"name": "unit", "cmd": [PY, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider",
                              "--ignore=tests/e2e", "--ignore=tests/contract"]},
    {"name": "contract on the fake", "cmd": [PY, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "tests/contract"]},
    {"name": "end to end", "cmd": [PY, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider", "tests/e2e"]},
    {"name": "one process", "cmd": [PY, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider"]},   # plain `pytest`, every folder in one run
    {"name": "live smoke", "cmd": [PY, "tools/live_smoke.py"]},
]


HELPERS = ("overlay", "crashreport", "launcher", "helper", "webhelper", "service")   # parts of launchers, not games


def running_game(processes: list[dict]) -> str | None:
    """The name of a game in the process list, or None. A game runs from a Steam folder or is a `-Win64-Shipping` exe.
    The overlay and crash helpers that launchers keep running are not games."""
    for proc in processes:
        name = proc.get("Name") or ""
        path = (proc.get("ExecutablePath") or "").lower()
        if any(word in name.lower() for word in HELPERS):
            continue
        if name.lower().endswith("-win64-shipping.exe") or "\\steamapps\\common\\" in path:
            return name
    return None


def process_list() -> list[dict]:
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-CimInstance Win32_Process | Select-Object Name,ExecutablePath | ConvertTo-Json -Compress"],
                         capture_output=True, text=True, timeout=60)
    try:
        data = json.loads(out.stdout or "[]")
    except ValueError:
        return []
    return data if isinstance(data, list) else [data]


def free_gb() -> float:
    """Free memory in GB. Windows: GlobalMemoryStatusEx. Linux: /proc/meminfo. Another system: unknown, so plenty (the tests then run)."""
    if sys.platform == "win32":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                        ("avail", ctypes.c_ulonglong), ("tpf", ctypes.c_ulonglong), ("apf", ctypes.c_ulonglong),
                        ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ave", ctypes.c_ulonglong)]
        s = Status()
        s.length = ctypes.sizeof(Status)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
        return s.avail / 1024 ** 3
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) / 1024 ** 2
    except OSError:
        pass
    return float("inf")


def _masked(text: str) -> str:
    """Test output can quote a response. Mask account numbers before it is printed."""
    sys.path.insert(0, str(ROOT / "src"))
    from pckit import redact
    return redact.mask_text(text)


def live_allowed() -> bool:
    named = os.environ.get("PCKIT_KEY_FILE")
    return bool(named) and Path(named).exists()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", help="run one step: lint, unit, contract, e2e or live")
    parser.add_argument("--no-live", action="store_true")
    args = parser.parse_args(argv)
    aliases = {"lint": "lint", "unit": "unit", "contract": "contract on the fake", "e2e": "end to end", "live": "live smoke"}
    steps = [s for s in STEPS if not args.only or s["name"] == aliases.get(args.only, args.only)]
    if not steps:
        print(f"No step named {args.only!r}.")
        return 2
    if not args.only and os.environ.get("PCKIT_GATE_WAIT_FOR_GAME") == "yes":
        game = running_game(process_list())
        if game:
            print(f"A game is running ({game}). The whole gate waits. Run a single step with --only, or try again later.")
            return 3
    rows = []
    for step in steps:
        name = step["name"]
        if name == "live smoke" and (args.no_live or not live_allowed()):
            rows.append((name, "skipped", "no key file or --no-live", 0.0))
            continue
        if name == "end to end" and free_gb() < MIN_FREE_GB:
            rows.append((name, "waits", f"under {MIN_FREE_GB} GB of memory free", 0.0))
            continue
        start = time.monotonic()
        result = subprocess.run(step["cmd"], cwd=ROOT, capture_output=True, text=True)
        took = time.monotonic() - start
        lines = [l for l in (result.stdout + result.stderr).strip().splitlines() if l.strip()]
        summary = lines[-1] if lines else ""
        rows.append((name, "pass" if result.returncode == 0 else "FAIL", summary, took))
        if result.returncode != 0:
            print(_masked("\n".join(lines[-40:])))
    width = max(len(r[0]) for r in rows)
    print()
    for name, state, summary, took in rows:
        print(f"{name:<{width}}  {state:<7}  {took:6.1f}s  {summary}")
    return 0 if all(r[1] in ("pass", "skipped") for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())

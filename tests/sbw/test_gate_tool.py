import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location("gate_tool", ROOT / "tools" / "gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_steps_run_in_the_documented_order():
    gate = load()
    assert [s["name"] for s in gate.STEPS] == ["lint", "unit", "contract on the fake", "end to end", "one process", "live smoke"]


def test_the_live_smoke_is_skipped_without_a_key_file(tmp_path, monkeypatch):
    gate = load()
    monkeypatch.delenv("PCKIT_KEY_FILE", raising=False)
    assert gate.live_allowed() is False
    monkeypatch.setenv("PCKIT_KEY_FILE", str(tmp_path / "missing.json"))
    assert gate.live_allowed() is False
    key = tmp_path / "k.json"
    key.write_text("{}")
    monkeypatch.setenv("PCKIT_KEY_FILE", str(key))
    assert gate.live_allowed() is True
    assert not hasattr(gate, "DEFAULT_KEY_FILE")


def test_memory_floor_is_eight_gb(monkeypatch):
    gate = load()
    assert gate.MIN_FREE_GB == 8
    monkeypatch.setattr(gate.sys, "platform", "darwin")
    assert gate.free_gb() == float("inf")          # on another system no Windows call is made (the browser tests then run)
    from tests.e2e import conftest
    monkeypatch.setattr(conftest.sys, "platform", "darwin")
    assert conftest.free_gb() == float("inf")

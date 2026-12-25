import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location("gate_tool", ROOT / "tools" / "gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_game_in_the_process_list_stops_the_gate():
    gate = load()
    procs = [{"Name": "chrome.exe", "ExecutablePath": r"C:\Program Files\Google\Chrome\chrome.exe"},
             {"Name": "ExampleGame-Win64-Shipping.exe", "ExecutablePath": r"D:\Games\ExampleGame\ExampleGame-Win64-Shipping.exe"}]
    assert gate.running_game(procs) == "ExampleGame-Win64-Shipping.exe"


def test_a_steam_game_by_folder():
    gate = load()
    procs = [{"Name": "thing.exe", "ExecutablePath": r"C:\Program Files (x86)\Steam\steamapps\common\Thing\thing.exe"}]
    assert gate.running_game(procs) == "thing.exe"


def test_editors_and_browsers_are_not_games():
    gate = load()
    procs = [{"Name": "Unity.exe", "ExecutablePath": r"C:\Program Files\Unity\Editor\Unity.exe"},
             {"Name": "RobloxStudioBeta.exe", "ExecutablePath": r"C:\Roblox\RobloxStudioBeta.exe"},
             {"Name": "python.exe", "ExecutablePath": None}]
    assert gate.running_game(procs) is None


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


def test_a_running_game_does_not_stop_the_gate_unless_the_environment_asks(monkeypatch, capsys):
    """A judge with an editor or a store client open must be able to run the gate."""
    gate = load()
    monkeypatch.setattr(gate, "process_list", lambda: [{"Name": "ExampleGame-Win64-Shipping.exe", "ExecutablePath": r"D:\Games\x.exe"}])
    monkeypatch.setattr(gate, "STEPS", [{"name": "lint", "cmd": [gate.PY, "-c", "print('ok')"]}])
    monkeypatch.delenv("PCKIT_GATE_WAIT_FOR_GAME", raising=False)
    assert gate.main([]) == 0
    monkeypatch.setenv("PCKIT_GATE_WAIT_FOR_GAME", "yes")
    assert gate.main([]) == 3
    assert "A game is running" in capsys.readouterr().out


def test_memory_floor_is_eight_gb(monkeypatch):
    gate = load()
    assert gate.MIN_FREE_GB == 8
    monkeypatch.setattr(gate.sys, "platform", "darwin")
    assert gate.free_gb() == float("inf")          # on another system no Windows call is made (the browser tests then run)
    from tests.e2e import conftest
    monkeypatch.setattr(conftest.sys, "platform", "darwin")
    assert conftest.free_gb() == float("inf")


def test_the_epic_overlay_helper_is_not_a_game():
    gate = load()
    procs = [{"Name": "StoreOverlayRenderer-Win64-Shipping.exe",
              "ExecutablePath": r"C:\Program Files (x86)\Store Client\overlay\StoreOverlayRenderer-Win64-Shipping.exe"},
             {"Name": "CrashReportClient.exe", "ExecutablePath": r"D:\Games\Thing\Engine\Binaries\CrashReportClient.exe"}]
    assert gate.running_game(procs) is None
    assert gate.running_game(procs + [{"Name": "ExampleGame-Win64-Shipping.exe", "ExecutablePath": r"D:\Games\ExampleGame-Win64-Shipping.exe"}]) == "ExampleGame-Win64-Shipping.exe"

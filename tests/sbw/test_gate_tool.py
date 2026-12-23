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
             {"Name": "Marvel-Win64-Shipping.exe", "ExecutablePath": r"D:\Games\Marvel\Marvel-Win64-Shipping.exe"}]
    assert gate.running_game(procs) == "Marvel-Win64-Shipping.exe"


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


def test_the_live_smoke_is_skipped_without_a_key_file(tmp_path):
    gate = load()
    assert gate.live_allowed(tmp_path / "missing.json") is False
    key = tmp_path / "k.json"
    key.write_text("{}")
    assert gate.live_allowed(key) is True


def test_memory_floor_is_eight_gb():
    assert load().MIN_FREE_GB == 8


def test_the_epic_overlay_helper_is_not_a_game():
    gate = load()
    procs = [{"Name": "EOSOverlayRenderer-Win64-Shipping.exe",
              "ExecutablePath": r"C:\Program Files (x86)\Epic Games\Epic Online Services\managedArtifacts\x\EOSOverlayRenderer-Win64-Shipping.exe"},
             {"Name": "CrashReportClient.exe", "ExecutablePath": r"D:\Games\Thing\Engine\Binaries\CrashReportClient.exe"}]
    assert gate.running_game(procs) is None
    assert gate.running_game(procs + [{"Name": "Marvel-Win64-Shipping.exe", "ExecutablePath": r"D:\Games\Marvel-Win64-Shipping.exe"}]) == "Marvel-Win64-Shipping.exe"

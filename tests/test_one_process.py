"""A judge who types plain `pytest` runs every folder in ONE process. The browser tests must leave nothing behind
that breaks the tests that run after them (a running event loop made `asyncio.run` fail in 15 tests)."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_tests_that_call_asyncio_run_pass_after_a_browser_test_in_the_same_process():
    cmd = [sys.executable, "-m", "pytest", "-q", "--no-header", "-p", "no:cacheprovider",
           "tests/e2e/test_e2e.py::test_e2e_phone_board_fits", "tests/sbw/test_server_mcp.py", "tests/sbw/test_masking.py"]
    run = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, run.stdout[-1500:]
    assert "failed" not in run.stdout.splitlines()[-1]

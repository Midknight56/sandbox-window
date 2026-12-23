import pytest

from pckit import guard


def test_guard_blocks_live_write():
    with pytest.raises(guard.LiveCatalogRefused):
        guard.check("AWS", write=True, env={})


def test_guard_blocks_live_write_even_with_env():
    with pytest.raises(guard.LiveCatalogRefused):
        guard.check("AWS", write=True, env={"PCKIT_ALLOW_LIVE_READ": "yes"})


def test_guard_blocks_live_read_without_env():
    with pytest.raises(guard.LiveCatalogRefused):
        guard.check("AWS", write=False, env={})
    with pytest.raises(guard.LiveCatalogRefused):
        guard.check("AWS", write=False, env={"PCKIT_ALLOW_LIVE_READ": "no"})


def test_guard_allows_live_read_with_env():
    guard.check("AWS", write=False, env={"PCKIT_ALLOW_LIVE_READ": "yes"})


def test_guard_sandbox_always_passes():
    guard.check("Sandbox", write=True, env={})
    guard.check("Sandbox", write=False, env={})


@pytest.mark.parametrize("bad", ["sandbox", "aws", "", "Prod", None])
def test_guard_rejects_unknown_catalog(bad):
    with pytest.raises(ValueError):
        guard.check(bad, write=False, env={})


def test_guard_reads_real_environment(monkeypatch):
    monkeypatch.setenv("PCKIT_ALLOW_LIVE_READ", "yes")
    guard.check("AWS", write=False)
    monkeypatch.delenv("PCKIT_ALLOW_LIVE_READ")
    with pytest.raises(guard.LiveCatalogRefused):
        guard.check("AWS", write=False)

import pytest

from pckit import config
from pckit.fake import FakePartnerCentral
from sandbox_window import context


@pytest.fixture
def settings(tmp_path):
    return config.Settings(key_file=None, profile=None, data_dir=tmp_path / "data", source_product="Sandbox Window")


@pytest.fixture
def fake(now):
    """A Sandbox like the real one today: no valid solution."""
    return FakePartnerCentral(clock=now)


@pytest.fixture
def fake_ok(fake):
    """A Sandbox where a valid solution exists, so the whole path works."""
    fake.add_solution("S-1234567")
    return fake


@pytest.fixture
def make_ctx(settings, now):
    def make(fake_backend, agent=None):
        return context.fake_context(settings, fake_backend, agent=agent, now=now)
    return make


@pytest.fixture
def ctx(make_ctx, fake_ok):
    return make_ctx(fake_ok)

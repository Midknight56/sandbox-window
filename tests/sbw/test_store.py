from sandbox_window.store import Store


def test_remember_and_lookup(tmp_path):
    s = Store(tmp_path)
    s.remember("opportunity", "harbour", "O1", "week")
    row = s.lookup("opportunity", "harbour")
    assert row["remote_id"] == "O1" and row["fixture"] == "week" and row["created_utc"]


def test_lookup_missing_is_none(tmp_path):
    assert Store(tmp_path).lookup("opportunity", "nope") is None


def test_remember_replaces(tmp_path):
    s = Store(tmp_path)
    s.remember("opportunity", "k", "O1", "f")
    s.remember("opportunity", "k", "O2", "f")
    assert s.lookup("opportunity", "k")["remote_id"] == "O2" and len(s.all("opportunity")) == 1


def test_all_by_kind(tmp_path):
    s = Store(tmp_path)
    s.remember("opportunity", "a", "O1", "f")
    s.remember("attribution", "a", "ra-1", "f")
    assert [r["remote_id"] for r in s.all("opportunity")] == ["O1"]


def test_snapshots(tmp_path):
    s = Store(tmp_path)
    s.add_snapshot("one", tmp_path / "one.json")
    s.add_snapshot("two", tmp_path / "two.json")
    assert [x["name"] for x in s.snapshots()] == ["one", "two"]
    assert s.snapshot("one")["path"].endswith("one.json")
    assert s.snapshot("none") is None


def test_events_since(tmp_path):
    s = Store(tmp_path)
    s.add_event({"utc": "2026-12-22T10:00:00+00:00", "detail_type": "Opportunity Updated", "catalog": "Sandbox", "identifier": "O1", "raw": {}})
    s.add_event({"utc": "2026-12-22T11:00:00+00:00", "detail_type": "Opportunity Created", "catalog": "Sandbox", "identifier": "O2", "raw": {}})
    assert len(s.events()) == 2
    assert [e["identifier"] for e in s.events(since="2026-12-22T10:30:00+00:00")] == ["O2"]
    assert s.last_event_utc() == "2026-12-22T11:00:00+00:00"


def test_file_name(tmp_path):
    Store(tmp_path)
    assert (tmp_path / "sbw.db").exists()

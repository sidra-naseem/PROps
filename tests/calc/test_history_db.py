import pytest

from calculator import history


@pytest.fixture
def db(tmp_path):
    return str(tmp_path / "h.db")


def test_add_and_list_newest_first(db):
    history.add_record(db, "add", [1, 2], 3)
    history.add_record(db, "sqrt", [9], 3)
    rows = history.list_records(db)
    assert [r["operation"] for r in rows] == ["sqrt", "add"]
    assert rows[1]["operands"] == [1, 2]


def test_clear(db):
    history.add_record(db, "add", [1, 2], 3)
    history.clear_records(db)
    assert history.list_records(db) == []


def test_unavailable_database_raises_history_error(tmp_path):
    bad = str(tmp_path / "no_such_dir" / "h.db")
    with pytest.raises(history.HistoryError):
        history.add_record(bad, "add", [1, 2], 3)
    with pytest.raises(history.HistoryError):
        history.list_records(bad)

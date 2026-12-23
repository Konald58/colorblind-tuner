import pytest

from colorblind_tuner import store
from colorblind_tuner.filters import OFF, FakeFilter, FilterError, FilterState, recommended_state

BEFORE = FilterState(True, 8, 0.4, 0.6, 0.8)


def test_save_then_restore_returns_the_exact_state():
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    guard.write(OFF)
    guard.write(recommended_state("protan", 0.75))
    assert store.load_previous() == BEFORE
    assert guard.restore()
    assert fake.state == BEFORE
    assert not store.default_path().exists()
    assert not guard.restore()
    assert list(store.default_path().parent.iterdir()) == []


@pytest.mark.parametrize(
    "text",
    [
        "{",
        "[]",
        '{"enabled": 1}',
        '{"enabled": "no", "type_code": 2, "red": 1, "green": 1, "blue": 1}',
        '{"enabled": true, "type_code": 2, "red": 7, "green": 1, "blue": 1}',
    ],
)
def test_corrupt_file_is_logged_and_ignored(text, caplog):
    path = store.default_path()
    path.parent.mkdir(parents=True)
    path.write_text(text)
    assert store.load_previous() is None
    assert "Ignoring unreadable" in caplog.text


def test_failed_write_restores():
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    fake.fail_writes = 1
    with pytest.raises(FilterError):
        guard.write(OFF)
    assert fake.state == BEFORE
    assert store.load_previous() is None


def test_failed_restore_keeps_the_file_for_next_time(caplog):
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    fake.fail_writes = 2
    with pytest.raises(FilterError):
        guard.write(OFF)
    assert store.load_previous() == BEFORE
    assert "Could not restore" in caplog.text


def test_apply_keeps_the_original_apart_from_crash_recovery():
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    guard.apply(OFF)
    assert fake.state == OFF and store.load_previous() is None
    # A later start recovers nothing and can still undo.
    later = store.GuardedFilter(fake)
    assert later.restore() is False
    assert fake.state == OFF and later.has_original()
    assert later.restore_original() is True
    assert fake.state == BEFORE and not later.has_original()
    assert later.restore_original() is False


def test_applying_twice_keeps_the_oldest_original():
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    guard.apply(OFF)
    guard.apply(FilterState(True, 2, 1.0, 1.0, 1.0))
    guard.restore_original()
    assert fake.state == BEFORE


def test_a_failed_apply_records_no_original():
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    fake.fail_writes = 1
    with pytest.raises(FilterError):
        guard.apply(OFF)
    assert fake.state == BEFORE and not guard.has_original()


def test_a_failed_restore_keeps_the_original():
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    guard.apply(OFF)
    fake.fail_writes = 1
    with pytest.raises(FilterError):
        guard.restore_original()
    assert fake.state == OFF and guard.has_original()


def test_an_unreadable_original_is_set_aside_and_nothing_changes():
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    guard.original.parent.mkdir(parents=True)
    guard.original.write_text("{")
    with pytest.raises(FilterError, match="nothing was changed"):
        guard.apply(OFF)
    assert fake.state == BEFORE and fake.history == []
    assert guard.original.with_name("original-unreadable.json").read_text() == "{"
    guard.apply(OFF)
    guard.restore_original()
    assert fake.state == BEFORE


@pytest.mark.parametrize("by_hand", [OFF, FilterState(True, 4, 0.3, 0.3, 0.3)])
def test_changes_by_hand_between_applies_never_replace_the_original(by_hand):
    fake = FakeFilter(BEFORE)
    guard = store.GuardedFilter(fake)
    guard.apply(recommended_state("protan", 0.75))
    fake.state = by_hand
    guard.apply(recommended_state("protan", 1.0))
    guard.restore_original()
    assert fake.state == BEFORE
    assert list(guard.path.parent.iterdir()) == []

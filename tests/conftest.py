"""Test setup shared by every test file.

The app opens lists and calendars on "today", so tests pin today's date
(through scheduler.clock) to a day before the sample November schedule.
Without this, tests that pick "the first practice" break as the real
calendar moves past the sample dates.
"""
import os

import pytest

# Dec 9, 2026: the solver runs deterministically in tests, so a test gives the same schedule however
# busy the machine is. Before, it searched for a set number of seconds, so a loaded machine searched less
# and quality tests passed or failed by luck. 0.5 = half a "work unit" per second of a test's time limit.
os.environ.setdefault("COURT_DETERMINISTIC", "0.5")

# The big solver checks (whole simulated clubs, rebuilds and restores): minutes each. Skip them for a
# quick run with  pytest -m "not slow".
SLOW = {
    "test_hard_rules_hold", "test_usual_week_is_a_valid_week", "test_publish_and_what_changed",
    "test_undoing_an_extra_on_published_dates_moves_nothing_else", "test_rebuild_keeps_previous_schedule",
    "test_restore_skips_a_practice_moved_by_hand", "test_restore_published_version",
    "test_hs_boys_nets_never_come_down_from_530_to_720", "test_locked_published_dates_never_move",
    "test_one_off_no_date_doesnt_move_the_usual_week", "test_pairing_is_the_last_resort",
    "test_tough_week_pairing_avoids_back_to_backs", "test_storage_roundtrip_sqlite",
    "test_midweek_start_still_gets_two_practices", "test_restore_version_with_extra_practice",
    "test_calendar_exports",
}


def pytest_collection_modifyitems(items):
    for it in items:
        if it.originalname in SLOW:
            it.add_marker(pytest.mark.slow)

PINNED_TODAY = "2026-10-25"


@pytest.fixture(autouse=True)
def _pinned_today(monkeypatch):
    monkeypatch.setenv("COURT_TODAY", PINNED_TODAY)

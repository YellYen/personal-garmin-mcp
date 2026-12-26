from datetime import date, datetime, timezone

import pytest

from garmin_mcp import everfit_shape, strength_source, tools
from garmin_mcp.everfit import EverfitError

from .fakes import FakeEverfit, everfit_detail, everfit_item


def test_only_ticked_sets_and_pounds_become_kg():
    record = everfit_shape.session(everfit_item(), everfit_detail())
    assert [(s["reps"], s["kg"], s["lb"]) for s in record["sets"]] == [(10, 45.36, 100), (8, 47.63, 105)]
    assert record["sets_not_ticked"] == 1
    assert "Alex" not in str(record) and "private note" not in str(record)


def test_utc_start_becomes_local_time():
    record = everfit_shape.session(everfit_item(), everfit_detail(start="2030-03-14T23:30:00.000Z"))
    local = datetime(2030, 3, 14, 23, 30, tzinfo=timezone.utc).astimezone()
    assert (record["date"], record["time"]) == (local.date().isoformat(), local.strftime("%H:%M"))


def test_activity_uses_everfit(garmin):
    result = tools.get_activity_details(garmin, 123, FakeEverfit())
    assert result["source"] == "everfit"
    assert result["exercise_totals"] == [{"exercise": "Made-up Press", "sets": 2, "reps": 18,
                                          "max_kg": 47.6, "volume_kg": 835}]
    assert result["minutes"] == 45 and "mismatch" not in result


def test_falls_back_to_garmin_with_a_reason(garmin):
    class Broken(FakeEverfit):
        def assignments(self, start, end):
            raise EverfitError("Everfit returned HTTP 500 for workouts.")

    for everfit, reason in ((None, "not connected"), (Broken(), "HTTP 500"),
                            (FakeEverfit([]), "No logged")):
        result = tools.get_activity_details(garmin, 123, everfit)
        assert result["source"] == "garmin" and reason in result["source_reason"]
        assert result["sets"]


def test_two_workouts_on_one_day(garmin):
    unclear = FakeEverfit([(everfit_item("a"), everfit_detail(start=None)),
                           (everfit_item("b"), everfit_detail(start=None))])
    result = tools.get_activity_details(garmin, 123, unclear)
    assert len(result["everfit_candidates"]) == 2 and result["source"] == "garmin"

    activity = {"date": "2030-03-14", "time": "12:00", "minutes": 45}
    found = [{"date": "2030-03-14", "time": "12:05", "minutes": 40},
             {"date": "2030-03-14", "time": "18:00", "minutes": 40}]
    assert strength_source.match(activity, found) == found[:1]


def test_list_and_trends_use_everfit(garmin):
    listed = tools.list_activities(garmin, 7, None, FakeEverfit())["activities"][0]
    assert listed["source"] == "everfit" and listed["active_sets"] == 2

    result = tools.get_trends(garmin, everfit=FakeEverfit())
    assert result["strength_exercises"]["source"] == "everfit"
    assert list(result["training"]["exercises"]) == ["Made-up Press"]
    assert result["training"]["last_7d"]["active_sets"] == 2


def test_workout_done_on_another_day_than_scheduled():
    moved = FakeEverfit([(everfit_item(day="03-12-2030"), everfit_detail())])
    found = strength_source.sessions(moved, date(2030, 3, 14), date(2030, 3, 14))
    assert [s["date"] for s in found] == ["2030-03-14"]

import json

from garmin_mcp import tools

from .fakes import day


def test_long_ranges_are_chunked(garmin, api):
    result = tools.get_sleep(garmin, 70)
    spans = [c for c in api.calls if c[0] == "sleep"]
    assert len(spans) == 3 and len(result["days"]) == 70


def test_second_call_comes_from_cache(garmin, api):
    tools.get_sleep(garmin, 7)
    tools.get_sleep(garmin, 7)
    assert len(api.calls) == 1


def test_sentinels_are_missing_not_values(garmin):
    daily = tools.get_recovery(garmin, 3)["daily"]["days"][day(1)]
    assert "stress" not in daily and daily["resting_hr"] == 50


def test_unsupported_metric_is_reported(garmin, api):
    api.get_daily_hrv_summaries = lambda start, end: None
    assert tools.get_recovery(garmin, 7)["hrv"]["available"] is False
    assert tools.get_trends(garmin)["metrics"]["hrv"] == "not available"


def test_strength_details(garmin):
    result = tools.get_activity_details(garmin, 123)
    assert len(result["sets"]) == 3
    assert result["exercise_totals"][0]["max_kg"] == 42.5
    assert "mismatch" not in result


def test_edited_totals_are_flagged(garmin, api, monkeypatch):
    from . import fakes
    edited = fakes.ACTIVITY | {"summarizedExerciseSets": [
        {"category": "BENCH_PRESS", "sets": 3, "reps": 30, "maxWeight": 42500}]}
    monkeypatch.setattr(api, "search_activities", lambda **kw: [edited])
    assert tools.get_activity_details(garmin, 123)["mismatch"]


def test_no_identifiers_location_or_names_leak(garmin):
    output = json.dumps([
        tools.get_sleep(garmin), tools.get_recovery(garmin), tools.get_fitness(garmin),
        tools.list_activities(garmin), tools.get_activity_details(garmin, 123),
        tools.get_trends(garmin, include_daily=True),
    ])
    for private in ("999", "Sampletown", "Latitude", "userProfile", "ownerId"):
        assert private not in output


def test_trends_end_to_end(garmin):
    result = tools.get_trends(garmin, include_daily=True)
    assert result["metrics"]["resting_hr"]["days_with_data"] == "7/7 vs 28/28"
    assert result["metrics"]["stress"] == "not available"
    assert result["training"]["exercises"]["barbell_bench_press"]["last_7d"]["max_kg"] == 42.5
    assert len(result["daily"]["rows"]) == 36
    assert all(len(row) == len(result["daily"]["columns"]) for row in result["daily"]["rows"])

from garmin_mcp import trends

from .fakes import TODAY, day


def test_windows_do_not_overlap():
    recent, prior = trends.windows(TODAY)
    assert (len(recent), len(prior)) == (7, 28)
    assert recent[-1] == day(0) and recent[0] == day(6) and prior[-1] == day(7)


def test_change_and_coverage():
    series = {day(i): 60 for i in range(7)} | {day(i): 50 for i in range(7, 35)}
    result = trends.compare(series, TODAY)
    assert (result["last_7d"], result["prior_28d"], result["change"], result["change_pct"]) == (60, 50, 10, 20)
    assert "low_coverage" not in result


def test_missing_days_are_flagged_not_zeroed():
    result = trends.compare({day(0): 60, day(10): 50}, TODAY)
    assert result["last_7d"] == 60
    assert result["days_with_data"] == "1/7 vs 1/28"
    assert "few days" in result["low_coverage"]
    assert len(result["missing_recent_dates"]) == 6
    assert trends.compare({}, TODAY) == "not available"


def test_training_uses_weekly_average_and_counts_unweighted_sessions():
    def session(offset, weight):
        exercise = {"exercise": "squat", "sets": 3, "reps": 15}
        if weight:
            exercise |= {"max_kg": weight, "volume_kg": 15 * weight}
        return {"date": day(offset), "type": "strength_training", "minutes": 40, "exercises": [exercise]}

    result = trends.training([session(1, 60), session(8, 50), session(15, None)], TODAY)
    assert result["last_7d"]["sessions"] == 1
    assert result["prior_weekly_avg"]["sessions"] == 0.5
    squat = result["exercises"]["squat"]
    assert squat["last_7d"]["max_kg"] == 60
    assert squat["prior_weekly_avg"]["sessions_without_weight"] == 1

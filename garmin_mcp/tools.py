"""The read-only tools, written against a Garmin object so tests can fake it."""

from datetime import timedelta

from . import everfit_shape, metrics, strength, strength_source, trends
from .client import GarminError
from .everfit import EverfitError


def _range(garmin, days: int, limit: int):
    days = max(1, min(int(days), limit))
    end = garmin.today()
    return end - timedelta(days=days - 1), end


def _missing(start, end, records) -> list[str]:
    dates = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    return [d for d in dates if d not in records]


def _report(start, end, records, **extra) -> dict:
    if not records:
        return {"available": False,
                "note": f"No data from {start} to {end}. The device may not record this, or has not synced."}
    result = {"days": records, **extra}
    missing = _missing(start, end, records)
    if missing:
        result["missing_dates"] = missing
    return result


def _sleep(garmin, start, end):
    return metrics.by_day(garmin.by_range("get_daily_sleep_summaries", start, end, 28), metrics.sleep_day)


def _hrv(garmin, start, end):
    return metrics.by_day(
        garmin.by_range("get_daily_hrv_summaries", start, end, 28, "hrvSummaries"), metrics.hrv_day)


def _wellness(garmin, start, end):
    return metrics.by_day(
        garmin.by_range("get_daily_summaries", start, end, 28, "data"), metrics.wellness_day)


def get_sleep(garmin, days: int = 7) -> dict:
    start, end = _range(garmin, days, 90)
    return _report(start, end, _sleep(garmin, start, end))


def get_recovery(garmin, days: int = 7) -> dict:
    start, end = _range(garmin, days, 90)
    hrv, wellness = _hrv(garmin, start, end), _wellness(garmin, start, end)
    return {
        "hrv": _report(start, end, hrv),
        "daily": _report(start, end, wellness,
                         note=f"{end} is today, so its stress and Body Battery are partial."),
    }


def get_fitness(garmin, days: int = 90) -> dict:
    start, end = _range(garmin, days, 365)
    vo2 = metrics.vo2_history(garmin.by_range("get_daily_vo2_max", start, end, 90))
    ages = {}
    for label, day in (("now", end), ("28_days_ago", end - timedelta(days=28))):
        ages[label] = metrics.fitness_age(garmin.get("get_fitness_age", day.isoformat())) or "not available"
    return {"vo2_max": vo2 or "not available", "fitness_age": ages,
            "note": "VO2 max only updates after qualifying activities, so check last_updated."}


def get_everfit_workouts(garmin, everfit, days: int = 28) -> dict:
    start, end = _range(garmin, days, 90)
    found = strength_source.sessions(everfit, start, end)
    if not found:
        return {"available": False, "note": f"No logged Everfit workouts from {start} to {end}."}
    return {"from": start.isoformat(), "to": end.isoformat(), "source": "everfit",
            "workouts": found}


def list_activities(garmin, days: int = 28, activity_type: str | None = None, everfit=None) -> dict:
    start, end = _range(garmin, days, 365)
    rows = [metrics.activity(a) for a in garmin.activities(start, end)]
    if activity_type:
        rows = [r for r in rows if activity_type.lower() in (r.get("type") or "")]
    if any(strength_source.is_strength(r) for r in rows):
        try:
            strength_source.apply(rows, strength_source.sessions(everfit, start, end))
        except EverfitError as exc:
            for row in filter(strength_source.is_strength, rows):
                row.update(source="garmin", source_reason=str(exc))
    return {"from": start.isoformat(), "to": end.isoformat(), "count": len(rows), "activities": rows}


def get_activity_details(garmin, activity_id: int, everfit=None) -> dict:
    if int(activity_id) <= 0:
        raise GarminError("activity_id must be a positive number from list_activities.")
    raw = garmin.get("get_activity", int(activity_id)) or {}
    result = metrics.activity_detail(raw)
    if not result:
        return {"available": False, "note": "No such activity."}
    if "strength" not in result.get("type", "") and not result.get("active_sets"):
        return result

    try:
        if not result.get("date"):
            raise EverfitError("The activity has no date to match.")
        day = metrics.day_of(result["date"])
        matches = strength_source.match(result, strength_source.sessions(everfit, day, day))
        if len(matches) == 1:
            strength_source.use_everfit(result, matches[0])
            result["exercise_totals"] = result.pop("exercises")
            result["sets"] = matches[0]["sets"]
            if "sets_not_ticked" in matches[0]:
                result["sets_not_ticked"] = matches[0]["sets_not_ticked"]
            return result
        if matches:
            result["everfit_candidates"] = matches
            reason = "Several Everfit workouts could match, so none was chosen."
        else:
            reason = "No logged Everfit workout for this activity."
    except EverfitError as exc:
        reason = str(exc)
    result.update(source="garmin", source_reason=reason)

    totals = []
    if result.get("date"):
        day = metrics.day_of(result["date"])
        for item in garmin.activities(day, day):
            if item.get("activityId") == int(activity_id):
                totals = metrics.exercise_totals(item.get("summarizedExerciseSets"))
    result["exercise_totals"] = totals or "not available"

    try:
        fit = strength.fit_from_zip(garmin.activity_zip(activity_id))
        parsed = strength.parse_sets(fit) if fit else None
    except GarminError as exc:
        result["sets_note"] = f"Could not download the activity file. {exc}"
        return result
    except Exception as exc:
        result["sets_note"] = f"Could not read the activity file ({type(exc).__name__})."
        return result
    if not parsed or not parsed["sets"]:
        result["sets_note"] = "The activity file has no recorded sets."
        return result
    result.update({k: v for k, v in parsed.items() if v is not None})
    if totals:
        differences = strength.mismatches(parsed["sets"], totals)
        if differences:
            result["mismatch"] = differences
            result["mismatch_note"] = ("The FIT file is the original recording. Garmin's totals may "
                                       "include later edits (an inference, not confirmed).")
    for row in result["sets"]:
        row.pop("category", None)
    return result


def get_trends(garmin, include_daily: bool = False, everfit=None) -> dict:
    today = garmin.today()
    yesterday = today - timedelta(days=1)
    start = yesterday - timedelta(days=trends.RECENT_DAYS + trends.PRIOR_DAYS - 1)

    sleep = _sleep(garmin, start, today)
    hrv = _hrv(garmin, start, today)
    wellness = _wellness(garmin, start, yesterday)
    activities = [metrics.activity(a) for a in garmin.activities(start, yesterday)]

    lifted, source = None, {"source": "garmin"}
    try:
        found = strength_source.sessions(everfit, start, yesterday)
        if not found:
            raise EverfitError("No logged Everfit workouts in this period.")
        strength_source.apply(activities, found)
        lifted = [{"date": s["date"], "exercises": everfit_shape.totals(s["sets"])} for s in found]
        recent, _ = trends.windows(yesterday)
        in_recent = sum(s["date"] in recent for s in found)
        source = {
            "source": "everfit",
            "logged_workouts": f"{in_recent} in last 7 days, {len(found) - in_recent} in prior 28",
            "garmin_strength_without_everfit_log": [
                a.get("date") for a in activities
                if strength_source.is_strength(a) and a.get("source") == "garmin"],
        }
    except EverfitError as exc:
        source["source_reason"] = str(exc)

    def series(records, key):
        return {day: r[key] for day, r in records.items() if key in r}

    night = {"sleep_score": series(sleep, "score"), "sleep_hours": series(sleep, "hours"),
             "deep_min": series(sleep, "deep_min"), "rem_min": series(sleep, "rem_min"),
             "awake_min": series(sleep, "awake_min"), "hrv": series(hrv, "hrv")}
    daytime = {key: series(wellness, key) for key in
               ("resting_hr", "stress", "body_battery_high", "body_battery_low",
                "body_battery_charged", "body_battery_drained")}

    result = {
        "windows": {
            "sleep_and_hrv": f"last 7 days end {today}",
            "everything_else": f"last 7 days end {yesterday}",
        },
        "metrics": {**{k: trends.compare(v, today) for k, v in night.items()},
                    **{k: trends.compare(v, yesterday) for k, v in daytime.items()}},
        "training": trends.training(activities, yesterday, lifted),
        "strength_exercises": source,
    }
    latest_hrv = next((hrv[d] for d in sorted(hrv, reverse=True) if "baseline_low" in hrv[d]), None)
    if latest_hrv:
        result["hrv_baseline"] = {k: latest_hrv[k] for k in
                                  ("baseline_low", "baseline_high", "status", "weekly_avg")
                                  if k in latest_hrv}
    if include_daily:
        columns = [*night, *daytime, "training"]
        rows = []
        for i in range((today - start).days + 1):
            day = (start + timedelta(days=i)).isoformat()
            done = [f"{a.get('type')} {a.get('minutes', '?')}min load {a.get('load', '?')}"
                    for a in activities if a.get("date") == day]
            values = [source.get(day) for source in (*night.values(), *daytime.values())]
            rows.append([day, *values, "; ".join(done) or None])
        result["daily"] = {"columns": ["date", *columns], "rows": rows,
                           "note": "null means no data"}
    return result

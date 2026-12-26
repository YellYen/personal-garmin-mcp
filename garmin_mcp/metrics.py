"""Turn raw Garmin JSON into small per-day records.

Only the fields listed here are passed on, so profile IDs, device IDs, location,
GPS and activity names never reach the assistant. A value the device did not
record is left out; it is never reported as zero.
"""

from datetime import date


def num(value, minimum=0, digits=1):
    """A rounded number, or None for missing values and Garmin's negative sentinels."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < minimum:
        return None
    value = round(value, digits)
    return int(value) if value == int(value) else value


def positive(value, digits=1):
    result = num(value, digits=digits)
    return result or None


def clean(record: dict) -> dict:
    return {k: v for k, v in record.items() if v is not None and v != {} and v != []}


def _minutes(seconds):
    return None if num(seconds) is None else round(seconds / 60)


def sleep_day(item: dict) -> tuple[str, dict] | None:
    dto = item.get("dailySleepDTO", item) or {}
    day = dto.get("calendarDate")
    if not day or not positive(dto.get("sleepTimeSeconds")):
        return None
    scores = dto.get("sleepScores") or {}
    need = dto.get("sleepNeed") or {}
    return day, clean({
        "score": positive((scores.get("overall") or {}).get("value")),
        "hours": round(dto["sleepTimeSeconds"] / 3600, 2),
        "need_hours": round(need["actual"] / 60, 2) if positive(need.get("actual")) else None,
        "deep_min": _minutes(dto.get("deepSleepSeconds")),
        "light_min": _minutes(dto.get("lightSleepSeconds")),
        "rem_min": _minutes(dto.get("remSleepSeconds")),
        "awake_min": _minutes(dto.get("awakeSleepSeconds")),
        "awake_count": num(dto.get("awakeCount")),
        "sleep_stress": num(dto.get("avgSleepStress")),
    })


def hrv_day(item: dict) -> tuple[str, dict] | None:
    day = item.get("calendarDate")
    baseline = item.get("baseline") or {}
    record = clean({
        "hrv": positive(item.get("lastNightAvg")),
        "weekly_avg": positive(item.get("weeklyAvg")),
        "baseline_low": positive(baseline.get("balancedLow")),
        "baseline_high": positive(baseline.get("balancedUpper")),
        "status": item.get("status") if item.get("status") not in (None, "NONE", "INVALID") else None,
    })
    return (day, record) if day and record else None


def wellness_day(item: dict) -> tuple[str, dict] | None:
    day = item.get("calendarDate")
    heart = item.get("heartRate") or {}
    stress = item.get("stress") or {}
    battery = item.get("bodyBattery") or {}
    record = clean({
        "resting_hr": positive(heart.get("restingValue")),
        "stress": num(stress.get("avgLevel")),
        "body_battery_high": positive(battery.get("maxValue")),
        "body_battery_low": positive(battery.get("minValue")),
        "body_battery_charged": num(battery.get("chargedValue")),
        "body_battery_drained": num(battery.get("drainedValue")),
    })
    return (day, record) if day and record else None


def by_day(items: list, shape) -> dict[str, dict]:
    shaped = (shape(i) for i in items if isinstance(i, dict))
    return dict(sorted(s for s in shaped if s))


def vo2_history(items: list) -> dict:
    """For each sport, keep only the days on which the value changed."""
    result = {}
    for sport in ("generic", "cycling", "rowing"):
        points = {}
        for item in items:
            entry = (item or {}).get(sport) or {}
            value = positive(entry.get("vo2MaxPreciseValue")) or positive(entry.get("vo2MaxValue"))
            if value and entry.get("calendarDate"):
                points[entry["calendarDate"]] = value
        if not points:
            continue
        changes, last = [], None
        for day, value in sorted(points.items()):
            if value != last:
                changes.append([day, value])
                last = value
        result["running_or_general" if sport == "generic" else sport] = {
            "latest": last, "last_updated": max(points), "changes": changes}
    return result


def fitness_age(response) -> dict | None:
    if isinstance(response, list):
        response = response[-1] if response else None
    if not isinstance(response, dict) or not positive(response.get("fitnessAge")):
        return None
    components = {}
    for name, part in (response.get("components") or {}).items():
        part = part or {}
        components[name] = clean({
            "value": num(part.get("value")),
            "target": num(part.get("targetValue")),
            "potential_age": positive(part.get("potentialAge")),
            "stale": True if part.get("stale") else None,
        })
    return clean({
        "fitness_age": positive(response.get("fitnessAge")),
        "actual_age": positive(response.get("chronologicalAge")),
        "achievable": positive(response.get("achievableFitnessAge")),
        "components": components,
    })


def exercise_totals(sets: list) -> list[dict]:
    """Per-exercise totals from an activity summary. Weights arrive in grams."""
    totals = []
    for entry in sets or []:
        category = (entry.get("category") or "UNKNOWN").lower()
        name = (entry.get("subCategory") or "").lower()
        max_weight = positive(entry.get("maxWeight"))
        volume = positive(entry.get("volume"))
        totals.append(clean({
            "exercise": name or category,
            "category": category,
            "sets": positive(entry.get("sets")),
            "reps": positive(entry.get("reps")),
            "max_kg": round(max_weight / 1000, 1) if max_weight else None,
            "volume_kg": round(volume / 1000) if volume else None,
        }))
    return totals


def activity(item: dict) -> dict:
    """One row of the activity list."""
    start = item.get("startTimeLocal") or ""
    distance = positive(item.get("distance"))
    duration = positive(item.get("duration"))
    return clean({
        "id": item.get("activityId"),
        "date": start[:10] or None,
        "time": start[11:16] or None,
        "type": (item.get("activityType") or {}).get("typeKey"),
        "minutes": round(duration / 60) if duration else None,
        "km": round(distance / 1000, 2) if distance else None,
        "avg_hr": positive(item.get("averageHR")),
        "max_hr": positive(item.get("maxHR")),
        "calories": positive(item.get("calories"), 0),
        "load": positive(item.get("activityTrainingLoad"), 0),
        "aerobic_te": positive(item.get("aerobicTrainingEffect")),
        "anaerobic_te": positive(item.get("anaerobicTrainingEffect")),
        "active_sets": positive(item.get("activeSets")),
        "reps": positive(item.get("totalReps")),
        "exercises": exercise_totals(item.get("summarizedExerciseSets")),
    })


def activity_detail(response: dict) -> dict:
    summary = response.get("summaryDTO") or {}
    start = summary.get("startTimeLocal") or ""
    duration = positive(summary.get("duration"))
    distance = positive(summary.get("distance"))
    return clean({
        "id": response.get("activityId"),
        "date": start[:10] or None,
        "time": start[11:16] or None,
        "type": (response.get("activityTypeDTO") or {}).get("typeKey"),
        "minutes": round(duration / 60) if duration else None,
        "km": round(distance / 1000, 2) if distance else None,
        "avg_hr": positive(summary.get("averageHR")),
        "max_hr": positive(summary.get("maxHR")),
        "calories": positive(summary.get("calories"), 0),
        "load": positive(summary.get("activityTrainingLoad"), 0),
        "aerobic_te": positive(summary.get("trainingEffect")),
        "anaerobic_te": positive(summary.get("anaerobicTrainingEffect")),
        "body_battery_change": num(summary.get("differenceBodyBattery"), minimum=-100),
        "active_sets": positive(summary.get("activeSets")),
        "reps": positive(summary.get("totalReps") or summary.get("totalExerciseReps")),
    })


def day_of(value: str) -> date:
    return date.fromisoformat(value[:10])

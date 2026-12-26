"""Turn raw Everfit JSON into small workout records.

Only the fields listed here are passed on, so names, profile IDs, notes, videos and tokens never
reach the assistant. Only sets ticked as done are reported: an unticked set may still hold the
prescribed values, which are not the same as something lifted.
"""

from datetime import date, datetime

from .metrics import clean

KG_PER_LB = 0.45359237
STATUS = {1: "in_progress", 2: "completed"}


def scheduled(listing: dict) -> list[dict]:
    """The workouts in a list response that have been started or finished."""
    days = (listing.get("data") or listing)["day_data"]
    return [a for day in days or [] for a in day.get("assignments") or [] if a.get("status")]


def scheduled_day(item: dict) -> date:
    return datetime.strptime(item["day"], "%m-%d-%Y").date()


def _local(value) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
    except (AttributeError, ValueError):
        return None


def _number(value):
    """A positive number from Everfit's strings, or None."""
    try:
        number = round(float(value), 2)
    except (TypeError, ValueError):
        return None
    if not 0 < number < 1_000_000:
        return None
    return int(number) if number == int(number) else number


def _value(training_set: dict, key: str):
    return (training_set.get(key) or {}).get("value")


def _set(training_set: dict) -> dict:
    record = {}
    reps = _value(training_set, "reps")
    record["reps"] = _number(reps) if _number(reps) is not None else (str(reps)[:20] if reps else None)
    record["sec"] = _number(_value(training_set, "duration"))
    weight = _number(_value(training_set, "weight"))
    if weight is not None:
        unit = str(((training_set["weight"].get("set_unit") or {}).get("title")) or "").lower()
        if unit in ("lb", "lbs"):
            record["kg"] = round(weight * KG_PER_LB, 2)
            record["lb"] = weight
        elif unit in ("kg", "kgs"):
            record["kg"] = weight
        else:
            record["weight"] = f"{weight} {unit}".strip()
    return clean(record)


def session(item: dict, detail: dict) -> dict:
    """One workout: what was logged, set by set."""
    detail = detail.get("data") or detail
    start = _local(detail.get("start_date"))
    sets: list[dict] = []
    not_done = 0
    for section in detail.get("sections_complete") or []:
        part = section.get("type")
        for block in section.get("exercises") or []:
            for superset in block.get("supersets") or []:
                name = (superset.get("exercise") or {}).get("title") or "unknown"
                for training_set in superset.get("training_sets") or []:
                    if not training_set.get("is_completed"):
                        not_done += 1
                        continue
                    sets.append(clean({
                        "set": len(sets) + 1,
                        "exercise": name,
                        "section": part if part not in (None, "", "workout") else None,
                        **_set(training_set),
                        "each_side": True if superset.get("each_side") else None,
                    }))
    seconds = _number(detail.get("duration"))
    return clean({
        "date": (start.date() if start else scheduled_day(item)).isoformat(),
        "time": start.strftime("%H:%M") if start else None,
        "title": detail.get("title") or item.get("title"),
        "status": STATUS.get(item.get("status"), str(item.get("status"))),
        "minutes": round(seconds / 60) if seconds else None,
        "sets": sets,
        "sets_not_ticked": not_done or None,
    })


def totals(sets: list[dict]) -> list[dict]:
    """Per-exercise totals, in the same shape as metrics.exercise_totals."""
    grouped: dict[str, list[dict]] = {}
    for row in sets:
        grouped.setdefault(row["exercise"], []).append(row)
    result = []
    for name, rows in grouped.items():
        reps = [r["reps"] for r in rows if isinstance(r.get("reps"), (int, float))]
        weights = [r["kg"] for r in rows if r.get("kg")]
        volume = sum(r["kg"] * r["reps"] for r in rows
                     if r.get("kg") and isinstance(r.get("reps"), (int, float)))
        result.append(clean({
            "exercise": name,
            "sets": len(rows),
            "reps": sum(reps) or None,
            "max_kg": round(max(weights), 1) if weights else None,
            "volume_kg": round(volume) or None,
        }))
    return result

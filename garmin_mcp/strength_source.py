"""Everfit is the source for strength exercises, reps and weights; Garmin for everything else."""

from datetime import date, datetime, timedelta

from . import everfit_shape
from .everfit import EverfitError

CHUNK_DAYS = 60
RESCHEDULE_DAYS = 7  # a workout can be done some days before or after the day it was set for


def sessions(everfit, start: date, end: date) -> list[dict]:
    """Logged Everfit workouts performed from start to end."""
    if everfit is None or not everfit.configured():
        raise EverfitError("Everfit is not connected.")
    found = []
    try:
        chunk = start - timedelta(days=RESCHEDULE_DAYS)
        last = end + timedelta(days=RESCHEDULE_DAYS)
        while chunk <= last:
            chunk_end = min(chunk + timedelta(days=CHUNK_DAYS - 1), last)
            for item in everfit_shape.scheduled(everfit.assignments(chunk, chunk_end)):
                detail = everfit.assignment(item["_id"], everfit_shape.scheduled_day(item))
                record = everfit_shape.session(item, detail)
                if record.get("sets") and start.isoformat() <= record["date"] <= end.isoformat():
                    found.append(record)
            chunk = chunk_end + timedelta(days=1)
    except EverfitError:
        raise
    except Exception as exc:
        raise EverfitError(f"Could not read Everfit data ({type(exc).__name__}).") from None
    return sorted(found, key=lambda s: (s["date"], s.get("time", "")))


def _span(row: dict) -> tuple[datetime, datetime] | None:
    if not row.get("time"):
        return None
    start = datetime.fromisoformat(f"{row['date']}T{row['time']}")
    return start, start + timedelta(minutes=row.get("minutes") or 1)


def match(activity: dict, found: list[dict]) -> list[dict]:
    """The workouts that may be this activity: one if it is clear, several if it is not."""
    same_day = [s for s in found if s["date"] == activity.get("date")]
    mine = _span(activity)
    if len(same_day) < 2 or not mine:
        return same_day
    overlapping = [s for s in same_day
                   if (other := _span(s)) and other[0] < mine[1] and mine[0] < other[1]]
    return overlapping if len(overlapping) == 1 else same_day


def is_strength(activity: dict) -> bool:
    return "strength" in (activity.get("type") or "")


def use_everfit(activity: dict, session: dict) -> None:
    """Replace Garmin's guessed exercises and counts with what was logged."""
    exercises = everfit_shape.totals(session["sets"])
    activity["source"] = "everfit"
    activity["workout"] = session.get("title")
    activity["exercises"] = exercises
    activity["active_sets"] = len(session["sets"])
    reps = sum(e.get("reps", 0) for e in exercises)
    if reps:
        activity["reps"] = reps
    else:
        activity.pop("reps", None)


def apply(activities: list[dict], found: list[dict]) -> None:
    """Label every strength activity with its source, using each workout at most once."""
    used: list[dict] = []
    for activity in activities:
        if not is_strength(activity):
            continue
        matches = [s for s in match(activity, found) if s not in used]
        if len(matches) == 1:
            used.append(matches[0])
            use_everfit(activity, matches[0])
        else:
            activity["source"] = "garmin"
            activity["source_reason"] = (
                "Several Everfit workouts could match; see get_everfit_workouts." if matches
                else "No logged Everfit workout for this activity.")

"""Check what Garmin and Everfit actually return for your account.

Prints field names and types only, never values, so the output holds no health
data. Run from anywhere:  python scripts/check_shapes.py
"""

import re
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from garmin_mcp import strength  # noqa: E402
from garmin_mcp.client import Garmin, GarminError  # noqa: E402
from garmin_mcp.everfit import Everfit  # noqa: E402


def shape(value, prefix="", found=None):
    found = {} if found is None else found
    if isinstance(value, dict):
        for key, child in value.items():
            shape(child, f"{prefix}.{key}" if prefix else str(key), found)
    elif isinstance(value, list):
        for child in value[:20]:
            shape(child, prefix + "[]", found)
        if not value:
            found.setdefault(prefix + "[]", set()).add("empty")
    else:
        found.setdefault(prefix, set()).add(type(value).__name__)
    return found


def show(title, value):
    print(f"\n## {title}")
    for key, types in shape(value).items():
        print(f"  {key}: {'|'.join(sorted(types))}")


def training_sets(sections):
    for section in sections or []:
        for exercise in section.get("exercises") or []:
            for superset in exercise.get("supersets") or []:
                yield from superset.get("training_sets") or []


def pattern(value):
    """The form of a value with its digits hidden, such as 9-9 for a rep range."""
    if isinstance(value, str):
        return re.sub(r"\d+", "9", value)[:12] if re.search(r"\d", value) else "text" if value else "empty"
    return type(value).__name__


def check_everfit(today):
    everfit = Everfit()
    if not everfit.configured():
        print("\nEverfit: not connected (run scripts/everfit_login.py).")
        return
    listing = everfit.assignments(today - timedelta(days=59), today)
    show("everfit list", listing)
    days = (listing.get("data") or listing).get("day_data") or []
    found = [a for day in days for a in day.get("assignments") or []]
    print(f"\n  workouts: {len(found)}, by status: {dict(Counter(a.get('status') for a in found))}")
    by_status = {}
    for item in found:
        by_status.setdefault(item.get("status"), []).append(item)
    for status, items in sorted(by_status.items(), key=lambda pair: str(pair[0])):
        for item in items[-2:]:
            data = everfit.assignment(item["_id"], today).get("data") or {}
            show(f"everfit workout, status {status}", data)
            for name in ("sections_target", "sections_complete"):
                sets = list(training_sets(data.get(name)))
                print(f"\n  {name}: {len(sets)} sets, is_completed: "
                      f"{dict(Counter(s.get('is_completed') for s in sets))}")
                for field in ("weight", "reps", "duration"):
                    values = [s.get(field) or {} for s in sets]
                    print(f"    {field} forms: {dict(Counter(pattern(v.get('value')) for v in values))}")
                units = Counter((((s.get("weight") or {}).get("set_unit")) or {}).get("title") for s in sets)
                print(f"    weight units: {dict(units)}")


def main():
    garmin = Garmin()
    today = date.today()
    week, quarter = (today - timedelta(days=6)).isoformat(), (today - timedelta(days=89)).isoformat()
    calls = {
        "sleep": ("get_daily_sleep_summaries", week, today.isoformat()),
        "hrv": ("get_daily_hrv_summaries", week, today.isoformat()),
        "daily": ("get_daily_summaries", week, today.isoformat()),
        "vo2": ("get_daily_vo2_max", quarter, today.isoformat()),
        "fitness age": ("get_fitness_age", today.isoformat()),
    }
    for title, (method, *args) in calls.items():
        try:
            show(title, garmin._fetch(method, *args))
        except GarminError as exc:
            print(f"\n## {title}\n  failed: {exc}")

    try:
        check_everfit(today)
    except GarminError as exc:
        print(f"\nEverfit failed: {exc}")

    try:
        found = garmin.activities(today - timedelta(days=89), today)
        show("activity list", found)
        lifting = next((a for a in found if a.get("totalSets") or a.get("activeSets")), None)
        if not lifting:
            print("\nNo strength activity in the last 90 days.")
            return
        show("activity detail", garmin._fetch("get_activity", lifting["activityId"]))
        fit = strength.fit_from_zip(garmin.activity_zip(lifting["activityId"]))
        parsed = strength.parse_sets(fit)
        print(f"\n## strength file\n  sets: {len(parsed['sets'])}, without weight: "
              f"{parsed['sets_without_weight']}")
        print(f"  fields present: {sorted({k for s in parsed['sets'] for k in s})}")
    except GarminError as exc:
        print(f"\nactivities failed: {exc}")


if __name__ == "__main__":
    main()

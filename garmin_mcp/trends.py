"""Compare the last 7 days with the 4 weeks before. Missing days are never counted as zero."""

from datetime import date, timedelta

RECENT_DAYS = 7
PRIOR_DAYS = 28
MIN_RECENT = 4
MIN_PRIOR = 14


def windows(end: date) -> tuple[list[str], list[str]]:
    days = [(end - timedelta(days=i)).isoformat() for i in range(RECENT_DAYS + PRIOR_DAYS)]
    days.reverse()
    return days[-RECENT_DAYS:], days[:-RECENT_DAYS]


def compare(series: dict[str, float], end: date) -> dict | str:
    recent, prior = windows(end)
    now = [series[d] for d in recent if d in series]
    before = [series[d] for d in prior if d in series]
    if not now and not before:
        return "not available"
    result = {
        "last_7d": round(sum(now) / len(now), 1) if now else None,
        "prior_28d": round(sum(before) / len(before), 1) if before else None,
        "days_with_data": f"{len(now)}/{RECENT_DAYS} vs {len(before)}/{PRIOR_DAYS}",
    }
    if now and before:
        a, b = sum(now) / len(now), sum(before) / len(before)
        result["change"] = round(a - b, 1)
        if b:
            result["change_pct"] = round((a - b) / b * 100)
    flags = []
    if len(now) < MIN_RECENT:
        flags.append("few days in last 7")
    if len(before) < MIN_PRIOR:
        flags.append("few days in prior 28")
    missing = [d for d in recent if d not in series]
    if missing:
        result["missing_recent_dates"] = missing
    if flags:
        result["low_coverage"] = "; ".join(flags)
    return result


def _sum(rows: list[dict], key: str, weeks: int = 1):
    total = sum(r.get(key) or 0 for r in rows) / weeks
    return round(total, 1) if total else 0


def training(activities: list[dict], end: date, strength: list[dict] | None = None) -> dict:
    """Last week's totals against the average week of the four before.

    Per-exercise figures come from strength (rows with date and exercises) when it is given.
    """
    recent, prior = windows(end)
    now = [a for a in activities if a.get("date") in recent]
    before = [a for a in activities if a.get("date") in prior]

    def totals(rows, weeks):
        by_type: dict[str, int] = {}
        for row in rows:
            by_type[row.get("type") or "unknown"] = by_type.get(row.get("type") or "unknown", 0) + 1
        return {"sessions": round(len(rows) / weeks, 1),
                "minutes": _sum(rows, "minutes", weeks),
                "load": _sum(rows, "load", weeks),
                "active_sets": _sum(rows, "active_sets", weeks),
                "reps": _sum(rows, "reps", weeks),
                "sessions_by_type": {k: round(v / weeks, 1) for k, v in sorted(by_type.items())}}

    def exercises(rows):
        grouped: dict[str, list[dict]] = {}
        for row in rows:
            for entry in row.get("exercises", []):
                grouped.setdefault(entry["exercise"], []).append(entry)
        return grouped

    def exercise_stats(rows, weeks):
        if not rows:
            return None
        stats = {"sets": _sum(rows, "sets", weeks), "reps": _sum(rows, "reps", weeks)}
        weights = [r["max_kg"] for r in rows if r.get("max_kg")]
        if weights:
            stats["max_kg"] = max(weights)
            stats["volume_kg"] = _sum(rows, "volume_kg", weeks)
        if len(weights) < len(rows):
            stats["sessions_without_weight"] = len(rows) - len(weights)
        return stats

    lifted_now, lifted_before = now, before
    if strength is not None:
        lifted_now = [r for r in strength if r.get("date") in recent]
        lifted_before = [r for r in strength if r.get("date") in prior]
    ex_now, ex_before = exercises(lifted_now), exercises(lifted_before)
    return {
        "note": "prior_weekly_avg is the 4 prior weeks divided by 4. "
                "A day without an activity may be rest or an unrecorded session.",
        "last_7d": totals(now, 1),
        "prior_weekly_avg": totals(before, PRIOR_DAYS // 7),
        "exercises": {
            name: {"last_7d": exercise_stats(ex_now.get(name), 1),
                   "prior_weekly_avg": exercise_stats(ex_before.get(name), PRIOR_DAYS // 7)}
            for name in sorted(set(ex_now) | set(ex_before))
        },
    }

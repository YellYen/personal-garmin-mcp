"""Read strength sets (reps, weight, rest) from an original FIT activity file."""

import io
import zipfile

from garmin_fit_sdk import Decoder, Profile, Stream

MAX_FIT_BYTES = 50 * 1024 * 1024


def fit_from_zip(content: bytes) -> bytes | None:
    """Return the FIT file inside a download, read in memory (nothing is extracted to disk)."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        for info in archive.infolist():
            if info.filename.lower().endswith(".fit") and info.file_size <= MAX_FIT_BYTES:
                return archive.read(info)
    return None


def _first(value):
    return value if isinstance(value, list) else [value]


def _exercise(message: dict) -> str | None:
    subtypes = _first(message.get("category_subtype"))
    for index, category in enumerate(_first(message.get("category"))):
        if not isinstance(category, str) or category == "unknown":
            continue
        names = Profile["types"].get(f"{category}_exercise_name", {})
        subtype = subtypes[index] if index < len(subtypes) else None
        return names.get(subtype) or category
    return None


def parse_sets(fit: bytes) -> dict:
    messages, _errors = Decoder(Stream.from_byte_array(bytearray(fit))).read()
    sets: list[dict] = []
    unit = None
    for message in messages.get("set_mesgs", []):
        duration = message.get("duration")
        if message.get("set_type") == "rest":
            if sets and duration:
                sets[-1]["rest_sec"] = sets[-1].get("rest_sec", 0) + round(duration)
            continue
        unit = message.get("weight_display_unit") or unit
        weight = message.get("weight")
        record = {
            "set": len(sets) + 1,
            "exercise": _exercise(message) or "unknown",
            "category": next((c for c in _first(message.get("category")) if isinstance(c, str)), "unknown"),
            "reps": message.get("repetitions"),
            "kg": round(weight, 2) if weight else None,
            "sec": round(duration) if duration else None,
        }
        sets.append({k: v for k, v in record.items() if v is not None})
    return {"sets": sets, "weight_unit_on_watch": unit,
            "sets_without_weight": sum("kg" not in s for s in sets)}


def mismatches(sets: list[dict], totals: list[dict]) -> list[str]:
    """Compare per-set data with Garmin's per-exercise totals, grouped by category."""
    def group(rows, reps_key, weight_key):
        grouped: dict[str, list] = {}
        for row in rows:
            entry = grouped.setdefault(row.get("category", "unknown"), [0, 0.0])
            entry[0] += row.get(reps_key) or 0
            entry[1] = max(entry[1], row.get(weight_key) or 0)
        return grouped

    ours, theirs = group(sets, "reps", "kg"), group(totals, "reps", "max_kg")
    found = []
    for category in sorted(set(ours) | set(theirs)):
        file_reps, file_kg = ours.get(category, [0, 0])
        total_reps, total_kg = theirs.get(category, [0, 0])
        if file_reps != total_reps or abs(file_kg - total_kg) > 0.5:
            found.append(f"{category}: FIT file {file_reps} reps, max {file_kg:g} kg; "
                         f"Garmin totals {total_reps} reps, max {total_kg:g} kg")
    return found

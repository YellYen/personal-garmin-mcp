from garmin_mcp import strength

from .fakes import fit_zip


def test_parses_sets_reps_weight_and_rest():
    parsed = strength.parse_sets(strength.fit_from_zip(fit_zip()))
    first, second, third = parsed["sets"]
    assert (first["reps"], first["kg"], first["sec"], first["rest_sec"]) == (10, 40, 30, 90)
    assert first["category"] == "bench_press"
    assert first["exercise"] == "barbell_bench_press"
    assert second["kg"] == 42.5
    assert "kg" not in third
    assert parsed["sets_without_weight"] == 1
    assert parsed["weight_unit_on_watch"] == "kilogram"


def test_mismatch_only_when_totals_differ():
    sets = [{"category": "squat", "reps": 8, "kg": 60}]
    assert strength.mismatches(sets, [{"category": "squat", "reps": 8, "max_kg": 60}]) == []
    assert strength.mismatches(sets, [{"category": "squat", "reps": 10, "max_kg": 60}])

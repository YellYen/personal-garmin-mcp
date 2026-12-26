"""Made-up data only. Nothing here comes from a real account."""

import io
import zipfile
from datetime import date, datetime, timedelta, timezone

from garmin_fit_sdk import Encoder, Profile

TODAY = date(2030, 3, 15)


def day(offset: int) -> str:
    return (TODAY - timedelta(days=offset)).isoformat()


def fit_zip(sets=((10, 40.0), (8, 42.5), (6, None))) -> bytes:
    """A tiny strength activity: bench press sets with a 90 s rest after each."""
    encoder = Encoder()
    when = datetime(2030, 3, 14, 12, 0, tzinfo=timezone.utc)
    encoder.on_mesg(Profile["mesg_num"]["FILE_ID"], {"type": "activity", "time_created": when})
    index = 0
    for reps, kg in sets:
        active = {"message_index": index, "timestamp": when, "set_type": "active", "duration": 30,
                  "repetitions": reps, "category": ["bench_press"], "category_subtype": [1],
                  "weight_display_unit": "kilogram"}
        if kg is not None:
            active["weight"] = kg
        encoder.on_mesg(Profile["mesg_num"]["SET"], active)
        encoder.on_mesg(Profile["mesg_num"]["SET"],
                        {"message_index": index + 1, "timestamp": when, "set_type": "rest", "duration": 90})
        index += 2
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("123_ACTIVITY.fit", bytes(encoder.close()))
    return buffer.getvalue()


ACTIVITY = {
    "activityId": 123, "activityName": "Sampletown Strength", "startTimeLocal": f"{day(1)} 12:00:00",
    "activityType": {"typeKey": "strength_training"}, "duration": 2700.0, "activityTrainingLoad": 60.0,
    "activeSets": 3, "totalReps": 24, "startLatitude": 1.23, "ownerId": 999,
    "summarizedExerciseSets": [{"category": "BENCH_PRESS", "subCategory": "BARBELL_BENCH_PRESS",
                                "sets": 3, "reps": 24, "maxWeight": 42500, "volume": 740000}],
}


class FakeApi:
    """Stands in for GarminPersonalApiClient."""

    def __init__(self):
        self.calls = []

    def _days(self, start, end):
        a, b = date.fromisoformat(start), date.fromisoformat(end)
        return [(a + timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]

    def get_daily_sleep_summaries(self, start, end):
        self.calls.append(("sleep", start, end))
        return [{"calendarDate": d, "userProfilePK": 999, "sleepTimeSeconds": 27000,
                 "deepSleepSeconds": 3600, "sleepScores": {"overall": {"value": 80}},
                 "sleepNeed": {"actual": 480}} for d in self._days(start, end)]

    def get_daily_hrv_summaries(self, start, end):
        return {"userProfilePk": 999, "hrvSummaries": [
            {"calendarDate": d, "lastNightAvg": 55, "weeklyAvg": 54, "status": "BALANCED",
             "baseline": {"balancedLow": 48, "balancedUpper": 62}} for d in self._days(start, end)]}

    def get_daily_summaries(self, start, end):
        return {"data": [{"calendarDate": d, "userProfilePk": 999,
                          "heartRate": {"restingValue": 50}, "stress": {"avgLevel": -1},
                          "bodyBattery": {"maxValue": 90, "minValue": 20}} for d in self._days(start, end)]}

    def search_activities(self, **kwargs):
        inside = kwargs["start_date"] <= day(1) <= kwargs["end_date"]
        return [ACTIVITY] if inside and kwargs["start"] == 0 else []

    def get_activity(self, activity_id):
        return {"activityId": activity_id, "activityName": "Sampletown Strength", "locationName": "Sampletown",
                "activityTypeDTO": {"typeKey": "strength_training"},
                "summaryDTO": {"startTimeLocal": f"{day(1)}T12:00:00.0", "duration": 2700, "totalReps": 24}}

    def download_activity(self, activity_id):
        return fit_zip()

    def get_daily_vo2_max(self, start, end):
        return [{"generic": {"calendarDate": d, "vo2MaxValue": 45}} for d in self._days(start, end)[::10]]

    def get_fitness_age(self, when):
        return [{"fitnessAge": 30.2, "chronologicalAge": 35, "components": {"rhr": {"value": 50}}}]


def everfit_item(item_id="a1", day="03-14-2030", status=2):
    return {"_id": item_id, "day": day, "status": status, "title": "Upper A"}


def everfit_detail(start="2030-03-14T12:02:00"):
    # No zone on the default start, so it is read as local time and the date is the same everywhere.
    def made(reps, pounds, done=True):
        return {"reps": {"value": str(reps)}, "is_completed": done,
                "weight": {"value": str(pounds), "set_unit": {"title": "lb"}}}

    superset = {"exercise": {"title": "Made-up Press"}, "note": "private note",
                "training_sets": [made(10, 100), made(8, 105), made(8, 105, done=False)]}
    return {"data": {"title": "Upper A", "start_date": start, "duration": 2400, "client": "Alex",
                     "sections_complete": [{"type": "workout", "exercises": [{"supersets": [superset]}]}]}}


class FakeEverfit:
    """Stands in for garmin_mcp.everfit.Everfit."""

    def __init__(self, workouts=None):
        self.workouts = [(everfit_item(), everfit_detail())] if workouts is None else workouts

    def configured(self):
        return True

    def assignments(self, start, end):
        found = [item for item, _ in self.workouts
                 if start <= datetime.strptime(item["day"], "%m-%d-%Y").date() <= end]
        return {"day_data": [{"assignments": found}]}

    def assignment(self, assignment_id, day):
        return next(d for item, d in self.workouts if item["_id"] == assignment_id)

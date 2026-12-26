"""MCP server entry point (stdio). Claude Desktop runs this file."""

from fastmcp import FastMCP

from garmin_mcp import tools
from garmin_mcp.client import Garmin
from garmin_mcp.everfit import Everfit

INSTRUCTIONS = """Read-only access to the user's own Garmin data and Everfit workout log.
When explaining why a metric changed:
- Show the numbers first: both averages, the change and the days with data.
- Label every cause as inference. Data that moves together is not proof of cause.
- Say when data is missing or coverage is low.
- Do not invent a training readiness or recovery score.
Strength data:
- Everfit is the source for exercises, reps and weights. Garmin is the source for time, heart
  rate, load and recovery. Say so when a result is marked source: garmin, and give the reason.
- Everfit sets are only those ticked as done. With each_side, reps are per side.
- Do not compare exercise names across the two sources.
- Weights are in kilograms. Convert if the user lifts in pounds.
- One recorded set with very many reps or a long duration may be several real sets recorded
  together. Say so before comparing set counts.
This is not medical advice."""

READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": True}

mcp = FastMCP("garmin", instructions=INSTRUCTIONS, mask_error_details=True)
garmin = Garmin()
everfit = Everfit()


def tool(function):
    return mcp.tool(function, annotations=READ_ONLY, output_schema=None)


@tool
def get_sleep(days: int = 7) -> dict:
    """Sleep score, hours, need and stages per night (1-90 days, ending today)."""
    return tools.get_sleep(garmin, days)


@tool
def get_recovery(days: int = 7) -> dict:
    """HRV with baseline range and status, resting heart rate, stress and Body Battery per day."""
    return tools.get_recovery(garmin, days)


@tool
def get_fitness(days: int = 90) -> dict:
    """VO2 max changes over the period, and fitness age now and 28 days ago."""
    return tools.get_fitness(garmin, days)


@tool
def list_activities(days: int = 28, activity_type: str | None = None) -> dict:
    """Recent activities with strength totals. activity_type filters by name, e.g. strength, running."""
    return tools.list_activities(garmin, days, activity_type, everfit)


@tool
def get_activity_details(activity_id: int) -> dict:
    """One activity. For strength training, every set with exercise, reps, weight (kg) and rest."""
    return tools.get_activity_details(garmin, activity_id, everfit)


@tool
def get_everfit_workouts(days: int = 28) -> dict:
    """Workouts logged in Everfit (1-90 days): exercise, reps and weight for every set done,
    including workouts with no Garmin recording."""
    return tools.get_everfit_workouts(garmin, everfit, days)


@tool
def get_trends(include_daily: bool = False) -> dict:
    """Last 7 days against the previous 4 weeks: sleep, HRV, heart rate, stress, Body Battery,
    training and strength per exercise. Use include_daily=true to investigate why something changed."""
    return tools.get_trends(garmin, include_daily, everfit)


if __name__ == "__main__":
    mcp.run(show_banner=False)

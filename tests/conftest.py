import pytest

from garmin_mcp.client import Garmin

from .fakes import TODAY, FakeApi


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def garmin(api, tmp_path):
    return Garmin(connect=lambda force=False: api, cache_dir=tmp_path / "cache",
                  activity_dir=tmp_path / "activities", today=lambda: TODAY)

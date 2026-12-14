from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from pipeline import transform

BKK = ZoneInfo("Asia/Bangkok")


def make_data(times, pm25, pm10):  # fake JSON
    return {"hourly": {"time": times, "pm2_5": pm25, "pm10": pm10}}


def test_transform_converts_columns_to_rows():
    # Arrange
    data = make_data(
        ["2026-12-12T00:00", "2026-12-12T01:00"], [17.2, 16.4], [30.1, 29.5]
    )
    # Act
    rows = transform("Bangkok", data)
    # Assert
    assert rows == [
        ("Bangkok", datetime(2026, 12, 12, 0, 0, tzinfo=BKK), 17.2, 30.1),
        ("Bangkok", datetime(2026, 12, 12, 1, 0, tzinfo=BKK), 16.4, 29.5),
    ]


def test_transform_timestamps_are_bangkok_time():
    rows = transform("Bangkok", make_data(["2026-12-12T00:00"], [1.0], [2.0]))
    assert rows[0][1].utcoffset().total_seconds() == 7 * 3600  # UTC+7


def test_transform_keeps_missing_values_as_none():
    rows = transform("Bangkok", make_data(["2026-12-12T00:00"], [None], [None]))
    assert rows[0][2] is None
    assert rows[0][3] is None


def test_transform_fails_when_lengths_differ():
    data = make_data(["2026-12-12T00:00", "2026-12-12T01:00"], [1.0], [2.0, 3.0])
    with pytest.raises(ValueError):
        transform("Bangkok", data)

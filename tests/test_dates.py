import pytest

from sailing.dates import get_weekend_dates


def dates(as_of):
    return [d["date"] for d in get_weekend_dates(as_of)["days"]]


@pytest.mark.parametrize("as_of, expected", [
    ("2026-11-30", ["2026-12-04", "2026-12-05", "2026-12-06"]),  # Monday    -> coming weekend
    ("2026-12-03", ["2026-12-04", "2026-12-05", "2026-12-06"]),  # Thursday  -> coming weekend
    ("2026-12-04", ["2026-12-04", "2026-12-05", "2026-12-06"]),  # Friday    -> Fri, Sat, Sun
    ("2026-12-05", ["2026-12-05", "2026-12-06"]),                # Saturday  -> Sat, Sun
    ("2026-12-06", ["2026-12-06"]),                              # Sunday    -> Sun only
    ("2026-12-31", ["2027-01-01", "2027-01-02", "2027-01-03"]),  # across a year end
])
def test_which_days(as_of, expected):
    assert dates(as_of) == expected


def test_shape_and_day_names():
    assert get_weekend_dates("2026-12-05") == {
        "as_of": "2026-12-05",
        "days": [{"day": "Saturday", "date": "2026-12-05"},
                 {"day": "Sunday", "date": "2026-12-06"}],
    }


def test_bad_date_raises():
    with pytest.raises(ValueError):
        get_weekend_dates("12/4/2026")

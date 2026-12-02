"""get_weekend_dates: which weekend days to rank, from as_of.

  as_of on Mon–Thu  -> the coming Friday, Saturday and Sunday
  as_of on Friday   -> Friday, Saturday, Sunday (today counts)
  as_of on Saturday -> Saturday, Sunday (what's left of this weekend)
  as_of on Sunday   -> Sunday only
"""
from datetime import date as Date, timedelta

FRIDAY, SUNDAY = 4, 6  # date.weekday(): Monday is 0, Sunday is 6


def get_weekend_dates(as_of: str) -> dict:
    d = Date.fromisoformat(as_of)
    if d.weekday() >= FRIDAY:
        start = d                                            # in the weekend: start today
    else:
        start = d + timedelta(days=FRIDAY - d.weekday())     # Mon–Thu: the coming Friday
    days = [start + timedelta(days=n) for n in range(SUNDAY - start.weekday() + 1)]
    return {"as_of": as_of,
            "days": [{"day": NAMES[day.weekday() - FRIDAY], "date": day.isoformat()} for day in days]}


NAMES = ["Friday", "Saturday", "Sunday"]  # fixed, so it never depends on the machine's locale

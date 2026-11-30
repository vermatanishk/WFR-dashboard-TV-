"""
Single "as of" switch for the whole refresh (owner, 2026-11-30: "update the refresh only till 27 Nov so all data is at the same level").
WFR_DATA_THROUGH=YYYY-MM-DD  -> every layer behaves as if the refresh ran on that day + 2 (T-2 = that day): complaints, Warehouse T-2, macro table, EOD, RCA, swap,
month table, gates and sanity check all stop at the same date.  Unset = the real clock (normal daily run).
Usage:  WFR_DATA_THROUGH=2026-11-27 python3 pipeline/refresh_all.py build
"""
import os
from datetime import date, datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def through():
    v = os.environ.get("WFR_DATA_THROUGH")
    return date.fromisoformat(v) if v else None


def today_ist():
    t = through()
    return t + timedelta(days=2) if t else datetime.now(IST).date()


def gen_ist(gen):
    """The pull time (aware datetime) as an IST datetime; under the override, noon of (through + 2 days)."""
    t = through()
    if t:
        return datetime(t.year, t.month, t.day, 12, tzinfo=IST) + timedelta(days=2)
    return gen.astimezone(IST)

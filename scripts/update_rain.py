import datetime as dt
import json
from pathlib import Path
import urllib.request

DATA_PATH = Path(__file__).resolve().parent.parent / "data.json"

STATION_ID = "USW00093206"
ACIS_URL = "https://data.rcc-acis.org/StnData"

START_DATE = dt.date(2026, 7, 1)
END_DATE = dt.date(2027, 6, 30)
ANNUAL_NORMAL_IN = 17.94

# 1991-2020 NCEI Monthly Climate Normals (inches) for USW00093206
MONTHLY_NORMALS = [
    ("2026-07", "July 2026",      0.02),
    ("2026-08", "August 2026",    0.03),
    ("2026-09", "September 2026", 0.11),
    ("2026-10", "October 2026",   0.92),
    ("2026-11", "November 2026",  1.43),
    ("2026-12", "December 2026",  3.27),
    ("2027-01", "January 2027",   3.86),
    ("2027-02", "February 2027",  3.54),
    ("2027-03", "March 2027",     3.17),
    ("2027-04", "April 2027",     1.05),
    ("2027-05", "May 2027",       0.47),
    ("2027-06", "June 2027",      0.07),
]


def fetch_prcp_range(sdate, edate):
    payload = json.dumps({
        "sid": STATION_ID,
        "sdate": sdate.isoformat(),
        "edate": edate.isoformat(),
        "elems": [{"name": "pcpn"}],
    }).encode("utf-8")

    req = urllib.request.Request(
        ACIS_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "slo-rain-tracker/1.0",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=60) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    daily_prcp_in = {}
    latest_date = None

    for date_str, val_str in result.get("data", []):
        if val_str in ("M", "S", ""):
            continue
        inches = 0.0 if val_str == "T" else float(val_str)
        d = dt.date.fromisoformat(date_str)
        daily_prcp_in[d] = inches
        if latest_date is None or d > latest_date:
            latest_date = d

    return daily_prcp_in, latest_date


def fetch_prcp():
    today = dt.date.today()
    return fetch_prcp_range(START_DATE, min(END_DATE, today))


def build_aligned_rain_year_series(start_year):
    """Fetch a historical Jul 1–Jun 30 rain year and align it onto START_DATE..END_DATE."""
    sdate = dt.date(start_year, 7, 1)
    edate = dt.date(start_year + 1, 6, 30)
    daily_prcp_in, _ = fetch_prcp_range(sdate, edate)

    series = []
    running_in = 0.0
    cur = sdate
    while cur <= edate:
        day_in = daily_prcp_in.get(cur, 0.0)
        running_in += day_in

        # Fold leap day (Feb 29) into Feb 28 so the 365-day series keeps the exact total
        if cur.month == 2 and cur.day == 29 and series:
            prev = series[-1]
            prev["rain_in"] = round(prev["rain_in"] + day_in, 2)
            prev["cum_in"] = round(running_in, 2)
            prev["cum_pct"] = round((running_in / ANNUAL_NORMAL_IN) * 100.0, 2)
        else:
            aligned_year = START_DATE.year if cur.month >= 7 else END_DATE.year
            aligned_date = dt.date(aligned_year, cur.month, cur.day)
            series.append({
                "date": aligned_date.isoformat(),
                "rain_in": round(day_in, 2),
                "cum_in": round(running_in, 2),
                "cum_pct": round((running_in / ANNUAL_NORMAL_IN) * 100.0, 2),
            })
        cur += dt.timedelta(days=1)

    return series


def fetch_daily_normals():
    payload = json.dumps({
        "sid": STATION_ID,
        "sdate": START_DATE.isoformat(),
        "edate": END_DATE.isoformat(),
        "elems": [{"name": "pcpn", "normal": "91"}],
    }).encode("utf-8")

    req = urllib.request.Request(
        ACIS_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "slo-rain-tracker/1.0",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=60) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    daily_norm_in = {}
    for date_str, val_str in result.get("data", []):
        if val_str in ("M", "S", ""):
            continue
        inches = 0.0 if val_str == "T" else float(val_str)
        daily_norm_in[dt.date.fromisoformat(date_str)] = inches

    return daily_norm_in


def main():
    daily_prcp_in, latest_date = fetch_prcp()
    if latest_date is None:
        raise RuntimeError("No 2026-27 observations returned from RCC-ACIS.")

    daily_norm_in = fetch_daily_normals()
    daily_normal_series = []
    running_norm_in = 0.0
    cur = START_DATE
    while cur <= END_DATE:
        day_norm = daily_norm_in.get(cur, 0.0)
        running_norm_in += day_norm
        daily_normal_series.append({
            "date": cur.isoformat(),
            "rain_in": round(day_norm, 2),
            "cum_in": round(running_norm_in, 2),
            "cum_pct": round((running_norm_in / ANNUAL_NORMAL_IN) * 100.0, 2),
        })
        cur += dt.timedelta(days=1)

    daily_series = []
    monthly_totals = {}
    running_in = 0.0
    cur = START_DATE

    while cur <= latest_date:
        day_in = daily_prcp_in.get(cur, 0.0)
        running_in += day_in
        ym = cur.strftime("%Y-%m")
        monthly_totals[ym] = monthly_totals.get(ym, 0.0) + day_in

        daily_series.append({
            "date": cur.isoformat(),
            "rain_in": round(day_in, 2),
            "cum_in": round(running_in, 2),
            "cum_pct": round((running_in / ANNUAL_NORMAL_IN) * 100.0, 2),
        })
        cur += dt.timedelta(days=1)

    latest_ym = latest_date.strftime("%Y-%m")
    monthly_rows = []
    for ym, label, normal in MONTHLY_NORMALS:
        if ym < latest_ym:
            status = "complete"
            rain = round(monthly_totals.get(ym, 0.0), 2)
        elif ym == latest_ym:
            status = "current"
            rain = round(monthly_totals.get(ym, 0.0), 2)
        else:
            status = "upcoming"
            rain = None
        monthly_rows.append({
            "month": label,
            "rain": rain,
            "normal": normal,
            "status": status,
        })

    daily_record_series = build_aligned_rain_year_series(2004)
    daily_closest_125_series = build_aligned_rain_year_series(1999)

    output = {
        "station_id": STATION_ID,
        "updated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_observation_date": latest_date.isoformat(),
        "annual_normal_in": ANNUAL_NORMAL_IN,
        "total_in": round(running_in, 2),
        "total_pct": round((running_in / ANNUAL_NORMAL_IN) * 100.0, 1),
        "daily": daily_series,
        "daily_normal": daily_normal_series,
        "daily_record": daily_record_series,
        "daily_closest_125": daily_closest_125_series,
        "monthly": monthly_rows,
    }

    if DATA_PATH.exists():
        try:
            with DATA_PATH.open("r", encoding="utf-8") as f:
                existing = json.load(f)
            if {k: v for k, v in existing.items() if k != "updated_utc"} == {
                k: v for k, v in output.items() if k != "updated_utc"
            }:
                print(f"No rainfall data changes since last update (through {latest_date}).")
                return
        except (OSError, json.JSONDecodeError):
            pass

    with DATA_PATH.open("w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Updated data.json through {latest_date}: {running_in:.2f} in ({output['total_pct']}%)")


if __name__ == "__main__":
    main()

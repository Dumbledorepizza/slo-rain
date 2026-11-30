import csv
import datetime as dt
import io
import json
import urllib.request

STATION_ID = "USW00093206"
CSV_URL = f"https://noaa-ghcn-pds.s3.amazonaws.com/csv/by_station/{STATION_ID}.csv"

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


def fetch_prcp():
    req = urllib.request.Request(CSV_URL, headers={"User-Agent": "slo-rain-tracker/1.0"})
    daily_prcp_in = {}
    latest_date = None

    with urllib.request.urlopen(req, timeout=60) as resp:
        text_stream = io.TextIOWrapper(resp, encoding="utf-8", newline="")
        reader = csv.reader(text_stream)
        for row in reader:
            if len(row) < 6:
                continue
            _, date_str, element, val_str, _, q_flag = row[:6]
            if element != "PRCP" or q_flag.strip():
                continue
            if date_str < "20260701" or date_str > "20270630":
                continue
            try:
                tenths_mm = int(val_str)
            except ValueError:
                continue
            if tenths_mm < 0:
                continue

            d = dt.date(int(date_str[:4]), int(date_str[4:6]), int(date_str[6:8]))
            inches = tenths_mm / 254.0  # tenths of mm -> inches
            daily_prcp_in[d] = inches
            if latest_date is None or d > latest_date:
                latest_date = d

    return daily_prcp_in, latest_date


def main():
    daily_prcp_in, latest_date = fetch_prcp()
    if latest_date is None:
        latest_date = START_DATE

    # Build cumulative daily array from July 1, 2026 through latest observation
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

    output = {
        "station_id": STATION_ID,
        "updated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_observation_date": latest_date.isoformat(),
        "annual_normal_in": ANNUAL_NORMAL_IN,
        "total_in": round(running_in, 2),
        "total_pct": round((running_in / ANNUAL_NORMAL_IN) * 100.0, 1),
        "daily": daily_series,
        "monthly": monthly_rows,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2)

    print(f"Updated data.json through {latest_date}: {running_in:.2f} in ({output['total_pct']}%)")


if __name__ == "__main__":
    main()

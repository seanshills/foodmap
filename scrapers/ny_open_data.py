"""
NY State Open Data — SNAP enrollment by county/district.

Uses the Socrata Open Data API (no key required for basic reads).
Dataset: SNAP Caseload and Expenditures
https://data.ny.gov/Human-Services/SNAP-Caseload-and-Expenditures/dq6j-8u8z

Covers Monroe County plus the broader Finger Lakes region.
"""

import requests
import pandas as pd

import db

DATASET_ID = "dq6j-8u8z"
BASE_URL   = f"https://data.ny.gov/resource/{DATASET_ID}.json"

# Finger Lakes region: district code -> (county name, FIPS)
FINGER_LAKES_DISTRICTS = {
    "18": ("Genesee County, NY",   "36037"),
    "24": ("Livingston County, NY","36051"),
    "26": ("Monroe County, NY",    "36055"),
    "32": ("Ontario County, NY",   "36069"),
    "34": ("Orleans County, NY",   "36073"),
    "45": ("Seneca County, NY",    "36099"),
    "54": ("Wayne County, NY",     "36117"),
    "56": ("Wyoming County, NY",   "36121"),
    "57": ("Yates County, NY",     "36123"),
}


def fetch_snap_data(district_codes: list[str], limit: int = 50000) -> pd.DataFrame:
    codes_sql = ",".join(f"'{c}'" for c in district_codes)
    print(f"Fetching NY SNAP data for {len(district_codes)} districts...")
    params = {
        "$limit": limit,
        "$order": "year DESC, month_code ASC",
        "$where": f"district_code in({codes_sql})",
    }
    resp = requests.get(BASE_URL, params=params, timeout=30)
    resp.raise_for_status()
    df = pd.DataFrame(resp.json())
    print(f"  Retrieved {len(df)} rows.")
    return df


def store_snap_data(df: pd.DataFrame) -> int:
    if df.empty:
        print("No SNAP data to store.")
        return 0

    df["year"]                  = pd.to_numeric(df["year"],                  errors="coerce")
    df["district_code"]         = df["district_code"].astype(str).str.strip()
    df["total_snap_households"] = pd.to_numeric(df["total_snap_households"], errors="coerce")
    df["total_snap_persons"]    = pd.to_numeric(df["total_snap_persons"],    errors="coerce")
    df["total_snap_benefits"]   = pd.to_numeric(df["total_snap_benefits"],   errors="coerce")

    # Annual averages per district
    annual = df.groupby(["year", "district_code"])[
        ["total_snap_households", "total_snap_persons", "total_snap_benefits"]
    ].mean().reset_index()

    rows_written = 0
    with db.get_conn() as conn:
        for _, row in annual.iterrows():
            year     = int(row["year"])
            dc       = str(int(float(row["district_code"])))
            if dc not in FINGER_LAKES_DISTRICTS:
                continue
            county_name, fips = FINGER_LAKES_DISTRICTS[dc]

            metric_pairs = [
                ("snap_households_avg",           row["total_snap_households"], "count"),
                ("snap_persons_avg",              row["total_snap_persons"],    "count"),
                ("snap_benefits_avg_monthly_usd", row["total_snap_benefits"],   "usd"),
            ]
            for metric, value, unit in metric_pairs:
                if pd.isna(value):
                    continue
                conn.execute(
                    """
                    INSERT INTO food_insecurity
                        (source, year, county_fips, county_name, metric, value, unit)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source, year, county_fips, metric)
                    DO UPDATE SET value=excluded.value, fetched_at=datetime('now')
                    """,
                    ("ny_open_data_snap", year, fips, county_name,
                     metric, round(float(value), 1), unit),
                )
                rows_written += 1

    counties = annual["district_code"].nunique()
    years    = annual["year"].nunique()
    print(f"NY Open Data SNAP: wrote {rows_written} rows "
          f"({counties} counties x {years} years).")
    return rows_written


def run() -> None:
    district_codes = list(FINGER_LAKES_DISTRICTS.keys())
    df = fetch_snap_data(district_codes)
    store_snap_data(df)


if __name__ == "__main__":
    db.init_db()
    run()

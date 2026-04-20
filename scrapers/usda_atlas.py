"""
USDA Food Environment Atlas scraper.

Downloads the USDA's county-level Excel file (publicly available, no API key)
and extracts food insecurity and food access metrics for Monroe County, NY.

FIPS for Monroe County, NY: 36055

Sheet structure note: row 0 is a section title ("INSECURITY"), so actual
column headers live in row 1 — we use skiprows=1 when reading.
"""

import io

import pandas as pd
import requests

import db

MONROE_FIPS = "36055"
ATLAS_URL = (
    "https://www.ers.usda.gov/media/5569/"
    "food-environment-atlas-data-download.xlsx?v=80646"
)

# Maps Atlas column name -> (metric slug, unit, approximate mid-year)
INSECURITY_COLS = {
    "FOODINSEC_18_20": ("insecurity_rate_18_20", "percent", 2019),
    "FOODINSEC_21_23": ("insecurity_rate_21_23", "percent", 2022),
    "CH_FOODINSEC_20_23": ("insecurity_rate_change_20_23", "percent_points", 2023),
    "VLFOODSEC_18_20": ("very_low_foodsec_rate_18_20", "percent", 2019),
    "VLFOODSEC_21_23": ("very_low_foodsec_rate_21_23", "percent", 2022),
    "CH_VLFOODSEC_20_23": ("very_low_foodsec_change_20_23", "percent_points", 2023),
}


def fetch_atlas_data() -> pd.DataFrame:
    print("Downloading USDA Food Environment Atlas...")
    resp = requests.get(ATLAS_URL, timeout=60)
    resp.raise_for_status()
    print(f"  Downloaded {len(resp.content) // 1024} KB.")
    xls = pd.ExcelFile(io.BytesIO(resp.content))
    # Row 0 is the sheet title; real headers are in row 1
    df = pd.read_excel(xls, sheet_name="INSECURITY", skiprows=1, dtype={"FIPS": str})
    df["FIPS"] = df["FIPS"].astype(str).str.zfill(5)
    return df


def store_atlas_data(df: pd.DataFrame) -> int:
    monroe = df[df["FIPS"] == MONROE_FIPS]
    if monroe.empty:
        print("Monroe County not found in USDA Atlas data — check FIPS.")
        return 0

    rows_written = 0
    with db.get_conn() as conn:
        for raw_col, (metric, unit, year) in INSECURITY_COLS.items():
            if raw_col not in monroe.columns:
                print(f"  Column {raw_col} not in sheet — skipping.")
                continue
            value = monroe.iloc[0][raw_col]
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
                ("usda_atlas", year, MONROE_FIPS, "Monroe County, NY",
                 metric, float(value), unit),
            )
            rows_written += 1

    print(f"USDA Atlas: wrote {rows_written} rows for Monroe County.")
    return rows_written


def run() -> None:
    df = fetch_atlas_data()
    store_atlas_data(df)


if __name__ == "__main__":
    db.init_db()
    run()

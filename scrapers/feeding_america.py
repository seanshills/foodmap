"""
Feeding America — Map the Meal Gap scraper.

The annual county-level food insecurity report is published as an Excel file.
We fetch the most recent publicly available release and store Monroe County data.

Monroe County FIPS: 36055
"""

import io

import pandas as pd
import requests

import db

MONROE_FIPS = "36055"

# Feeding America publishes MMG data here (2022 release = most recent as of 2024)
MMG_URL = (
    "https://map.feedingamerica.org/content/dam/feeding-america/"
    "research/map-the-meal-gap/2024/2022-mapthemealgap-data.xlsx"
)


def fetch_mmg_data() -> pd.DataFrame:
    print("Downloading Feeding America Map the Meal Gap data...")
    headers = {"User-Agent": "Mozilla/5.0 (FoodMap research project)"}
    resp = requests.get(MMG_URL, timeout=60, headers=headers)
    resp.raise_for_status()
    # Sheet 'County' has one row per county
    df = pd.read_excel(
        io.BytesIO(resp.content),
        sheet_name="County",
        dtype={"FIPS": str},
        skiprows=1,  # header row is row 2
    )
    # Normalize FIPS to 5-char zero-padded string
    fips_col = [c for c in df.columns if "fips" in c.lower()]
    if fips_col:
        df["FIPS"] = df[fips_col[0]].astype(str).str.zfill(5)
    return df


def store_mmg_data(df: pd.DataFrame, year: int = 2022) -> int:
    monroe = df[df["FIPS"] == MONROE_FIPS]
    if monroe.empty:
        print("Monroe County not found in MMG data.")
        return 0

    row = monroe.iloc[0]

    # Map column patterns to metric names (MMG columns vary slightly by year)
    metric_map = {
        "food insecurity rate": ("insecurity_rate", "percent"),
        "# of food insecure persons": ("food_insecure_persons", "count"),
        "cost per meal": ("cost_per_meal", "usd"),
        "weighted annual food budget shortfall": ("food_budget_shortfall", "usd"),
    }

    rows_written = 0
    with db.get_conn() as conn:
        for col in df.columns:
            col_lower = col.lower()
            for pattern, (metric, unit) in metric_map.items():
                if pattern in col_lower:
                    value = row[col]
                    if pd.isna(value):
                        break
                    conn.execute(
                        """
                        INSERT INTO food_insecurity
                            (source, year, county_fips, county_name, metric, value, unit)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(source, year, county_fips, metric)
                        DO UPDATE SET value=excluded.value, fetched_at=datetime('now')
                        """,
                        ("feeding_america_mmg", year, MONROE_FIPS,
                         "Monroe County, NY", metric, float(value), unit),
                    )
                    rows_written += 1
                    break

    print(f"Feeding America MMG: wrote {rows_written} rows for Monroe County.")
    return rows_written


def run() -> None:
    df = fetch_mmg_data()
    store_mmg_data(df)


if __name__ == "__main__":
    db.init_db()
    run()

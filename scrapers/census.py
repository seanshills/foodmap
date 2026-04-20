"""
Census Bureau API — demographic and income data by tract for Monroe County, NY.

Requires a free Census API key: https://api.census.gov/data/key_signup.html
Set CENSUS_API_KEY in your .env file.

Variables pulled from ACS 5-year estimates:
  B19013_001E  — Median household income
  B17001_002E  — Population below poverty level
  B17001_001E  — Total population for poverty determination
  B22010_002E  — Households receiving SNAP
  B22010_001E  — Total households
  B01003_001E  — Total population
"""

import os
import requests
import pandas as pd
from dotenv import load_dotenv

import db

load_dotenv()

MONROE_STATE = "36"
MONROE_COUNTY = "055"
ACS_YEAR = 2022  # most recent 5-year ACS

VARIABLES = [
    "B19013_001E",  # median household income
    "B17001_002E",  # below poverty
    "B17001_001E",  # poverty universe
    "B22010_002E",  # SNAP households
    "B22010_001E",  # total households
    "B01003_001E",  # total population
    "NAME",
]


def fetch_census_tracts(api_key: str) -> pd.DataFrame:
    url = f"https://api.census.gov/data/{ACS_YEAR}/acs/acs5"
    params = {
        "get": ",".join(VARIABLES),
        "for": "tract:*",
        "in": f"state:{MONROE_STATE} county:{MONROE_COUNTY}",
        "key": api_key,
    }
    print(f"Fetching ACS {ACS_YEAR} tract data for Monroe County...")
    resp = requests.get(url, params=params, timeout=30)
    resp.raise_for_status()

    data = resp.json()
    df = pd.DataFrame(data[1:], columns=data[0])
    print(f"  Retrieved {len(df)} census tracts.")
    return df


def store_census_data(df: pd.DataFrame) -> int:
    rows_written = 0
    with db.get_conn() as conn:
        for _, row in df.iterrows():
            tract_id = f"{MONROE_STATE}{MONROE_COUNTY}{row['tract']}"

            def safe_float(val, negate_sentinel=-666666666):
                try:
                    f = float(val)
                    return None if f == negate_sentinel else f
                except (TypeError, ValueError):
                    return None

            pop = safe_float(row.get("B01003_001E"))
            median_income = safe_float(row.get("B19013_001E"))
            poverty_pop = safe_float(row.get("B17001_002E"))
            poverty_universe = safe_float(row.get("B17001_001E"))
            snap_households = safe_float(row.get("B22010_002E"))

            poverty_rate = None
            if poverty_pop is not None and poverty_universe and poverty_universe > 0:
                poverty_rate = round(poverty_pop / poverty_universe * 100, 2)

            conn.execute(
                """
                INSERT INTO census_tracts
                    (tract_id, county_fips, population, median_income,
                     poverty_rate, snap_households, year)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tract_id) DO UPDATE SET
                    population=excluded.population,
                    median_income=excluded.median_income,
                    poverty_rate=excluded.poverty_rate,
                    snap_households=excluded.snap_households,
                    fetched_at=datetime('now')
                """,
                (tract_id, "36055", pop, median_income,
                 poverty_rate, snap_households, ACS_YEAR),
            )
            rows_written += 1

    print(f"Census tracts: wrote {rows_written} rows.")
    return rows_written


def run() -> None:
    api_key = os.getenv("CENSUS_API_KEY")
    if not api_key:
        print("CENSUS_API_KEY not set — skipping census scraper.")
        print("Get a free key at https://api.census.gov/data/key_signup.html")
        return
    df = fetch_census_tracts(api_key)
    store_census_data(df)


if __name__ == "__main__":
    db.init_db()
    run()

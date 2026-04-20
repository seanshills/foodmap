"""
SNAP trend analysis for Monroe County.

Pulls from the ny_open_data_snap source and computes derived metrics
useful for charting — YoY change, COVID-era deltas, benefit-per-person, etc.
"""

import pandas as pd
import db


def load_snap() -> pd.DataFrame:
    conn = db.get_conn()
    rows = conn.execute("""
        SELECT year, metric, value FROM food_insecurity
        WHERE source = 'ny_open_data_snap'
        ORDER BY year
    """).fetchall()

    df = pd.DataFrame([dict(r) for r in rows])
    # Pivot so each metric is a column
    df = df.pivot(index="year", columns="metric", values="value").reset_index()
    df.columns.name = None
    df = df.rename(columns={
        "snap_households_avg":          "households",
        "snap_persons_avg":             "persons",
        "snap_benefits_avg_monthly_usd": "benefits_monthly_usd",
    })
    df = df.sort_values("year").reset_index(drop=True)

    # Derived columns
    df["benefits_annual_usd"] = df["benefits_monthly_usd"] * 12
    df["benefit_per_person_monthly"] = (
        df["benefits_monthly_usd"] / df["persons"]
    ).round(2)
    df["persons_yoy_change"] = df["persons"].diff()
    df["persons_yoy_pct"] = (df["persons"].pct_change() * 100).round(1)

    return df


def summary(df: pd.DataFrame) -> None:
    peak = df.loc[df["persons"].idxmax()]
    recent = df[df["year"] <= 2024].iloc[-1]
    pre_covid = df[df["year"] == 2019].iloc[0]
    covid_peak = df[df["year"] == 2013].iloc[0]  # enrollment peak

    print("=== Monroe County SNAP Summary ===")
    print(f"  Data range       : {int(df['year'].min())} – {int(df['year'].max())}")
    print(f"  Peak enrollment  : {int(peak['persons']):,} people ({int(peak['year'])})")
    print(f"  Pre-COVID (2019) : {int(pre_covid['persons']):,} people")
    print(f"  Latest (2024)    : {int(recent['persons']):,} people")
    print(f"  Benefit/person   : ${recent['benefit_per_person_monthly']:.2f}/mo (2024)")
    print(f"  vs 2019          : ${pre_covid['benefit_per_person_monthly']:.2f}/mo")

    recession_start = df[df["year"] == 2008].iloc[0]
    recession_end   = df[df["year"] == 2013].iloc[0]
    added = recession_end["persons"] - recession_start["persons"]
    print(f"\n  Great Recession spike (2008→2013): +{int(added):,} people (+{added/recession_start['persons']*100:.0f}%)")

    covid_delta = df[df["year"] == 2022].iloc[0]["benefits_annual_usd"] - \
                  pre_covid["benefits_annual_usd"]
    print(f"  COVID benefit surge (2019→2022 annual): +${covid_delta/1e6:.1f}M")


if __name__ == "__main__":
    df = load_snap()
    summary(df)
    print()
    print(df[["year", "persons", "households", "benefit_per_person_monthly"]].to_string(index=False))

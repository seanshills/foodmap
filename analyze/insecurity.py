"""
Food insecurity rate analysis for Monroe County.

Combines USDA Atlas point-in-time rates with SNAP trend data
to build a unified picture of food need over time.
"""

import pandas as pd
import db


def load_insecurity_rates() -> pd.DataFrame:
    conn = db.get_conn()
    rows = conn.execute("""
        SELECT year, metric, value, unit FROM food_insecurity
        WHERE source = 'usda_atlas'
        ORDER BY year, metric
    """).fetchall()
    return pd.DataFrame([dict(r) for r in rows])


def load_combined() -> pd.DataFrame:
    """
    Merge SNAP person counts with insecurity rate snapshots.
    SNAP is annual; insecurity rates are period averages (mapped to mid-year).
    """
    from analyze.snap import load_snap
    snap = load_snap()[["year", "persons", "households", "benefit_per_person_monthly"]]

    rates = load_insecurity_rates()
    rate_wide = rates[rates["metric"].isin([
        "insecurity_rate_18_20", "insecurity_rate_21_23"
    ])].pivot(index="year", columns="metric", values="value").reset_index()
    rate_wide.columns.name = None

    df = snap.merge(rate_wide, on="year", how="left")
    return df


def summary() -> None:
    rates = load_insecurity_rates()
    print("=== Monroe County Food Insecurity (USDA Atlas) ===")
    for _, row in rates.iterrows():
        print(f"  {row['year']} | {row['metric']:<42} {row['value']:>5} {row['unit']}")

    print()
    print("Key takeaways:")
    r1819 = rates[rates["metric"] == "insecurity_rate_18_20"]["value"].values
    r2123 = rates[rates["metric"] == "insecurity_rate_21_23"]["value"].values
    if len(r1819) and len(r2123):
        delta = r2123[0] - r1819[0]
        print(f"  Insecurity rate rose {r1819[0]}% → {r2123[0]}% (+{delta:.1f} ppts, 2018–2023)")
        # Monroe County population ~750k
        affected = int(r2123[0] / 100 * 750_000)
        print(f"  At 12.3%, that's ~{affected:,} Monroe County residents facing food insecurity")


if __name__ == "__main__":
    summary()

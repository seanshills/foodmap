"""
FoodMap visualizations — generates four charts and saves to output/.

Charts:
  1. snap_enrollment.png   — SNAP persons enrolled 2002-2026 (annotated line)
  2. snap_benefits.png     — Monthly benefit per person over time (shows COVID surge)
  3. insecurity_rates.png  — Food insecurity rate comparison bar chart
  4. snap_households.png   — Households vs persons (divergence tells a story)

Run:  python viz/charts.py
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import matplotlib
matplotlib.use("Agg")  # non-interactive backend — saves files instead of showing window
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import matplotlib.patches as mpatches
import numpy as np

from analyze.snap import load_snap
from analyze.insecurity import load_insecurity_rates

OUTPUT = Path(__file__).parent.parent / "output"
OUTPUT.mkdir(exist_ok=True)

# ── Colour palette ──────────────────────────────────────────────────────────
C_BLUE   = "#2563EB"
C_RED    = "#DC2626"
C_AMBER  = "#D97706"
C_GREEN  = "#16A34A"
C_GRAY   = "#6B7280"
C_LIGHT  = "#EFF6FF"

RECESSION_SPAN = (2008, 2010)   # Great Recession shading
COVID_SPAN     = (2020, 2021)   # COVID shading


def _shade_events(ax, xmin, xmax):
    ax.axvspan(*RECESSION_SPAN, alpha=0.10, color=C_AMBER, label="Great Recession")
    ax.axvspan(*COVID_SPAN,     alpha=0.10, color=C_RED,   label="COVID-19")
    ax.set_xlim(xmin, xmax)


def _save(fig, name: str) -> Path:
    path = OUTPUT / name
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"  Saved -> {path}")
    return path


# ── Chart 1: SNAP Enrollment ────────────────────────────────────────────────
def chart_snap_enrollment(df) -> Path:
    fig, ax = plt.subplots(figsize=(11, 5))
    fig.patch.set_facecolor("white")

    years = df["year"].values
    persons = df["persons"].values

    _shade_events(ax, years[0], years[-1])
    ax.plot(years, persons, color=C_BLUE, linewidth=2.5, zorder=3)
    ax.fill_between(years, persons, alpha=0.08, color=C_BLUE)

    # Annotate key moments
    annotations = {
        2008: ("2008\nRecession\nbegins", "bottom"),
        2013: ("Peak:\n119,326", "top"),
        2020: ("COVID\npandemic", "bottom"),
        2022: ("Emergency\nallotments\npeak", "top"),
    }
    for yr, (label, va) in annotations.items():
        idx = df[df["year"] == yr].index
        if not idx.empty:
            y = df.loc[idx[0], "persons"]
            offset = 4500 if va == "top" else -4500
            ax.annotate(
                label, xy=(yr, y), xytext=(yr, y + offset),
                ha="center", va="bottom" if va == "top" else "top",
                fontsize=7.5, color=C_GRAY,
                arrowprops=dict(arrowstyle="-", color=C_GRAY, lw=0.8),
            )

    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{int(x):,}"))
    ax.set_xlabel("Year", fontsize=10)
    ax.set_ylabel("People enrolled in SNAP", fontsize=10)
    ax.set_title("SNAP Enrollment — Monroe County, NY  (2002 – 2026)",
                 fontsize=13, fontweight="bold", pad=12)
    ax.legend(fontsize=8, loc="upper left")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)

    return _save(fig, "snap_enrollment.png")


# ── Chart 2: Benefit per person ─────────────────────────────────────────────
def chart_benefit_per_person(df) -> Path:
    fig, ax = plt.subplots(figsize=(11, 5))
    fig.patch.set_facecolor("white")

    years = df["year"].values
    bpp   = df["benefit_per_person_monthly"].values

    _shade_events(ax, years[0], years[-1])
    ax.plot(years, bpp, color=C_GREEN, linewidth=2.5, zorder=3)
    ax.fill_between(years, bpp, alpha=0.08, color=C_GREEN)

    # Mark 2021 emergency allotment peak
    peak_idx = df["benefit_per_person_monthly"].idxmax()
    peak_yr  = int(df.loc[peak_idx, "year"])
    peak_val = df.loc[peak_idx, "benefit_per_person_monthly"]
    ax.annotate(
        f"${peak_val:.0f}/mo\n(emergency allotments)",
        xy=(peak_yr, peak_val),
        xytext=(peak_yr - 2, peak_val - 30),
        fontsize=8, color=C_GRAY,
        arrowprops=dict(arrowstyle="->", color=C_GRAY, lw=0.9),
    )

    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"${x:.0f}"))
    ax.set_xlabel("Year", fontsize=10)
    ax.set_ylabel("Avg monthly SNAP benefit per person", fontsize=10)
    ax.set_title("SNAP Benefit Per Person — Monroe County, NY  (2002 – 2026)",
                 fontsize=13, fontweight="bold", pad=12)
    ax.legend(fontsize=8, loc="upper left")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)

    return _save(fig, "snap_benefits.png")


# ── Chart 3: Food Insecurity Rate ────────────────────────────────────────────
def chart_insecurity_rates(rates_df) -> Path:
    # Filter to main insecurity rate metrics only
    show = rates_df[rates_df["metric"].isin([
        "insecurity_rate_18_20",
        "insecurity_rate_21_23",
        "very_low_foodsec_rate_18_20",
        "very_low_foodsec_rate_21_23",
    ])].copy()

    label_map = {
        "insecurity_rate_18_20":       "Food Insecure\n(2018–20)",
        "insecurity_rate_21_23":       "Food Insecure\n(2021–23)",
        "very_low_foodsec_rate_18_20": "Very Low\nFood Security\n(2018–20)",
        "very_low_foodsec_rate_21_23": "Very Low\nFood Security\n(2021–23)",
    }
    color_map = {
        "insecurity_rate_18_20":       C_BLUE,
        "insecurity_rate_21_23":       C_RED,
        "very_low_foodsec_rate_18_20": "#93C5FD",
        "very_low_foodsec_rate_21_23": "#FCA5A5",
    }

    show["label"] = show["metric"].map(label_map)
    show["color"] = show["metric"].map(color_map)

    fig, ax = plt.subplots(figsize=(9, 5))
    fig.patch.set_facecolor("white")

    x = np.arange(len(show))
    bars = ax.bar(x, show["value"], color=show["color"].values,
                  width=0.55, zorder=3, edgecolor="white", linewidth=0.5)

    for bar, val in zip(bars, show["value"]):
        ax.text(bar.get_x() + bar.get_width() / 2,
                bar.get_height() + 0.15,
                f"{val:.1f}%", ha="center", va="bottom",
                fontsize=10, fontweight="bold", color="#1F2937")

    ax.set_xticks(x)
    ax.set_xticklabels(show["label"].values, fontsize=9)
    ax.set_ylabel("Percent of county population", fontsize=10)
    ax.set_title("Food Insecurity Rates — Monroe County, NY",
                 fontsize=13, fontweight="bold", pad=12)
    ax.set_ylim(0, max(show["value"]) * 1.25)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.spines[["top", "right"]].set_visible(False)

    # Legend
    patches = [
        mpatches.Patch(color=C_BLUE, label="2018–20 period"),
        mpatches.Patch(color=C_RED,  label="2021–23 period"),
    ]
    ax.legend(handles=patches, fontsize=8, loc="upper right")

    # Population callout
    pct = show[show["metric"] == "insecurity_rate_21_23"]["value"].values
    if len(pct):
        ax.text(0.98, 0.60,
                f"≈{int(pct[0]/100*750_000):,}\nMonroe County\nresidents\naffected",
                transform=ax.transAxes, ha="right", va="top",
                fontsize=8.5, color=C_RED,
                bbox=dict(boxstyle="round,pad=0.4", facecolor="#FEF2F2",
                          edgecolor=C_RED, alpha=0.8))

    return _save(fig, "insecurity_rates.png")


# ── Chart 4: Households vs Persons ──────────────────────────────────────────
def chart_households_vs_persons(df) -> Path:
    """
    Divergence between households and persons enrolled reveals average
    household size shrinking — more single-person households seeking help.
    """
    fig, ax1 = plt.subplots(figsize=(11, 5))
    fig.patch.set_facecolor("white")
    ax2 = ax1.twinx()

    years = df["year"].values
    _shade_events(ax1, years[0], years[-1])

    ax1.plot(years, df["persons"].values,    color=C_BLUE,  lw=2.5, label="People enrolled")
    ax2.plot(years, df["households"].values, color=C_AMBER, lw=2.5, linestyle="--", label="Households enrolled")

    ax1.set_ylabel("People enrolled", color=C_BLUE,  fontsize=10)
    ax2.set_ylabel("Households enrolled", color=C_AMBER, fontsize=10)
    ax1.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{int(x):,}"))
    ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{int(x):,}"))
    ax1.tick_params(axis="y", colors=C_BLUE)
    ax2.tick_params(axis="y", colors=C_AMBER)

    ax1.set_xlabel("Year", fontsize=10)
    ax1.set_title("SNAP: People vs Households — Monroe County, NY",
                  fontsize=13, fontweight="bold", pad=12)

    # Combined legend
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, fontsize=8, loc="upper left")
    ax1.grid(axis="y", linestyle="--", alpha=0.3)
    ax1.spines[["top"]].set_visible(False)
    ax2.spines[["top"]].set_visible(False)

    return _save(fig, "snap_households_vs_persons.png")


# ── Main ─────────────────────────────────────────────────────────────────────
def run() -> list[Path]:
    print("Generating charts...")
    snap  = load_snap()
    rates = load_insecurity_rates()

    paths = [
        chart_snap_enrollment(snap),
        chart_benefit_per_person(snap),
        chart_insecurity_rates(rates),
        chart_households_vs_persons(snap),
    ]
    print(f"\nDone — {len(paths)} charts saved to output/")
    return paths


if __name__ == "__main__":
    run()

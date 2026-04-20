"""
FoodMap HTML report — bundles all charts + embedded map into one shareable file.

Generates output/report.html — a self-contained page with:
  - Header with key stats
  - 4 embedded chart images
  - Full-height interactive map (iframe)
  - Data sources footer

Run:  python viz/report.py
"""

import sys
import base64
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(__file__).parent.parent))

import db

OUTPUT = Path(__file__).parent.parent / "output"


def img_b64(path: Path) -> str:
    """Embed a PNG as a base64 data URI so the report is fully self-contained."""
    return base64.b64encode(path.read_bytes()).decode()


def get_stats() -> dict:
    conn = db.get_conn()

    snap_persons = conn.execute("""
        SELECT value, year FROM food_insecurity
        WHERE source='ny_open_data_snap' AND metric='snap_persons_avg'
        ORDER BY year DESC LIMIT 1
    """).fetchone()

    snap_peak = conn.execute("""
        SELECT value, year FROM food_insecurity
        WHERE source='ny_open_data_snap' AND metric='snap_persons_avg'
        ORDER BY value DESC LIMIT 1
    """).fetchone()

    insec_rate = conn.execute("""
        SELECT value FROM food_insecurity
        WHERE source='usda_atlas' AND metric='insecurity_rate_21_23'
    """).fetchone()

    insec_change = conn.execute("""
        SELECT value FROM food_insecurity
        WHERE source='usda_atlas' AND metric='insecurity_rate_change_20_23'
    """).fetchone()

    bpp = conn.execute("""
        SELECT value, year FROM food_insecurity
        WHERE source='ny_open_data_snap' AND metric='snap_benefits_avg_monthly_usd'
        ORDER BY value DESC LIMIT 1
    """).fetchone()

    n_sites = conn.execute("SELECT COUNT(*) FROM food_sites WHERE lat IS NOT NULL").fetchone()[0]

    return {
        "snap_persons":     int(snap_persons["value"]) if snap_persons else 0,
        "snap_year":        int(snap_persons["year"])  if snap_persons else 0,
        "snap_peak":        int(snap_peak["value"])    if snap_peak else 0,
        "snap_peak_year":   int(snap_peak["year"])     if snap_peak else 0,
        "insec_rate":       insec_rate["value"]        if insec_rate else 0,
        "insec_change":     insec_change["value"]      if insec_change else 0,
        "bpp_peak_year":    int(bpp["year"])           if bpp else 0,
        "n_sites":          n_sites,
        "affected":         int((insec_rate["value"] if insec_rate else 0) / 100 * 750_000),
        "generated":        date.today().strftime("%B %d, %Y"),
    }


def build_report() -> Path:
    s = get_stats()

    # Load chart images as base64
    charts = {
        "snap_enrollment":          OUTPUT / "snap_enrollment.png",
        "insecurity_rates":         OUTPUT / "insecurity_rates.png",
        "snap_benefits":            OUTPUT / "snap_benefits.png",
        "snap_households_persons":  OUTPUT / "snap_households_vs_persons.png",
    }
    missing = [k for k, p in charts.items() if not p.exists()]
    if missing:
        print(f"WARNING: missing chart files: {missing}")
        print("Run `python viz/charts.py` first.")

    imgs = {k: img_b64(p) for k, p in charts.items() if p.exists()}

    map_path = OUTPUT / "map.html"
    if not map_path.exists():
        print("WARNING: map.html not found. Run `python viz/map.py` first.")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Monroe County Food Insecurity Dashboard</title>
<style>
  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

  body {{
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    background: #F9FAFB;
    color: #1F2937;
    line-height: 1.6;
  }}

  /* ── Header ── */
  .header {{
    background: linear-gradient(135deg, #1E3A5F 0%, #2563EB 100%);
    color: white;
    padding: 48px 40px 40px;
  }}
  .header h1 {{
    font-size: 2rem;
    font-weight: 800;
    letter-spacing: -0.5px;
    margin-bottom: 6px;
  }}
  .header .subtitle {{
    font-size: 1rem;
    opacity: 0.8;
    margin-bottom: 36px;
  }}

  /* ── Key stat cards ── */
  .stats-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 16px;
    margin-top: 8px;
  }}
  .stat-card {{
    background: rgba(255,255,255,0.12);
    border: 1px solid rgba(255,255,255,0.2);
    border-radius: 12px;
    padding: 18px 20px;
    backdrop-filter: blur(4px);
  }}
  .stat-card .label {{
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    opacity: 0.75;
    margin-bottom: 4px;
  }}
  .stat-card .value {{
    font-size: 1.9rem;
    font-weight: 800;
    line-height: 1.1;
  }}
  .stat-card .note {{
    font-size: 0.72rem;
    opacity: 0.65;
    margin-top: 3px;
  }}
  .stat-card.red   .value {{ color: #FCA5A5; }}
  .stat-card.amber .value {{ color: #FCD34D; }}
  .stat-card.green .value {{ color: #6EE7B7; }}
  .stat-card.white .value {{ color: #fff; }}

  /* ── Main content ── */
  .content {{
    max-width: 1200px;
    margin: 0 auto;
    padding: 40px 24px;
  }}

  .section-title {{
    font-size: 1.25rem;
    font-weight: 700;
    color: #111827;
    margin-bottom: 6px;
    padding-bottom: 8px;
    border-bottom: 2px solid #E5E7EB;
  }}
  .section-desc {{
    font-size: 0.875rem;
    color: #6B7280;
    margin-bottom: 24px;
    margin-top: 6px;
  }}

  /* ── Charts ── */
  .charts-2col {{
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 24px;
    margin-bottom: 40px;
  }}
  .chart-card {{
    background: white;
    border-radius: 12px;
    box-shadow: 0 1px 6px rgba(0,0,0,0.07);
    overflow: hidden;
  }}
  .chart-card img {{
    width: 100%;
    height: auto;
    display: block;
  }}
  .chart-caption {{
    padding: 12px 16px;
    font-size: 0.78rem;
    color: #6B7280;
    border-top: 1px solid #F3F4F6;
  }}

  /* Wide chart (full width) */
  .chart-wide {{
    background: white;
    border-radius: 12px;
    box-shadow: 0 1px 6px rgba(0,0,0,0.07);
    overflow: hidden;
    margin-bottom: 40px;
  }}
  .chart-wide img {{ width: 100%; height: auto; display: block; }}

  /* ── Map section ── */
  .map-section {{ margin-bottom: 48px; }}
  .map-frame {{
    width: 100%;
    height: 600px;
    border: none;
    border-radius: 12px;
    box-shadow: 0 1px 6px rgba(0,0,0,0.10);
    display: block;
  }}

  /* ── Findings box ── */
  .findings {{
    background: white;
    border-radius: 12px;
    box-shadow: 0 1px 6px rgba(0,0,0,0.07);
    padding: 28px 32px;
    margin-bottom: 40px;
  }}
  .findings h3 {{
    font-size: 1rem;
    font-weight: 700;
    margin-bottom: 14px;
    color: #111827;
  }}
  .findings ul {{
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }}
  .findings li {{
    display: flex;
    gap: 10px;
    font-size: 0.9rem;
    color: #374151;
    align-items: flex-start;
  }}
  .findings li .dot {{
    width: 8px; height: 8px;
    border-radius: 50%;
    background: #2563EB;
    margin-top: 6px;
    flex-shrink: 0;
  }}
  .findings li .dot.red   {{ background: #DC2626; }}
  .findings li .dot.amber {{ background: #D97706; }}
  .findings li .dot.green {{ background: #16A34A; }}

  /* ── Footer ── */
  .footer {{
    background: #1F2937;
    color: #9CA3AF;
    padding: 28px 40px;
    font-size: 0.8rem;
  }}
  .footer a {{ color: #60A5FA; text-decoration: none; }}
  .footer .sources {{ margin-bottom: 8px; }}

  @media (max-width: 700px) {{
    .charts-2col {{ grid-template-columns: 1fr; }}
    .header h1 {{ font-size: 1.4rem; }}
    .stat-card .value {{ font-size: 1.5rem; }}
  }}
</style>
</head>
<body>

<!-- ═══════════════════════════════════════════════════════ HEADER -->
<div class="header">
  <h1>Monroe County Food Insecurity Dashboard</h1>
  <p class="subtitle">
    A data-driven picture of food access, SNAP enrollment, and pantry coverage
    in Monroe County, NY &mdash; built from public sources.
  </p>

  <div class="stats-grid">
    <div class="stat-card red">
      <div class="label">Food Insecure (2021&ndash;23)</div>
      <div class="value">{s['insec_rate']}%</div>
      <div class="note">+{s['insec_change']} ppts vs 2018&ndash;20 &bull; ~{s['affected']:,} residents</div>
    </div>
    <div class="stat-card white">
      <div class="label">On SNAP ({s['snap_year']} avg/mo)</div>
      <div class="value">{s['snap_persons']:,}</div>
      <div class="note">people enrolled monthly</div>
    </div>
    <div class="stat-card amber">
      <div class="label">SNAP Enrollment Peak</div>
      <div class="value">{s['snap_peak']:,}</div>
      <div class="note">people in {s['snap_peak_year']} (post-Recession high)</div>
    </div>
    <div class="stat-card green">
      <div class="label">Food Sites Mapped</div>
      <div class="value">{s['n_sites']}</div>
      <div class="note">pantries &amp; missions in Monroe County</div>
    </div>
  </div>
</div>

<!-- ═══════════════════════════════════════════════════════ CONTENT -->
<div class="content">

  <!-- Key findings -->
  <div class="findings">
    <h3>Key Findings</h3>
    <ul>
      <li>
        <span class="dot red"></span>
        <span>Food insecurity rose from <strong>10.5% to 12.3%</strong> between the 2018&ndash;20
        and 2021&ndash;23 periods &mdash; an estimated <strong>{s['affected']:,} Monroe County
        residents</strong> lacked reliable food access in the most recent period.</span>
      </li>
      <li>
        <span class="dot amber"></span>
        <span>SNAP enrollment nearly <strong>doubled during the Great Recession</strong>
        (2008&ndash;2013), rising from ~80,000 to {s['snap_peak']:,} people. Recovery was slow
        and gradual through the late 2010s.</span>
      </li>
      <li>
        <span class="dot red"></span>
        <span>COVID-era <strong>emergency allotments</strong> spiked average monthly benefits
        from ~$130 to over $240 per person in 2021, masking underlying need. When allotments
        expired in 2023, benefits collapsed &mdash; but enrollment stayed elevated.</span>
      </li>
      <li>
        <span class="dot green"></span>
        <span>Only <strong>{s['n_sites']} food pantries and missions</strong> are catalogued
        across Monroe County, concentrated in urban Rochester. Suburban and rural areas
        show a clear coverage gap.</span>
      </li>
    </ul>
  </div>

  <!-- Charts: SNAP trend (wide) -->
  <p class="section-title">SNAP Enrollment Trend (2002&ndash;2026)</p>
  <p class="section-desc">
    Monthly average SNAP enrollment for Monroe County, showing the full impact of the
    Great Recession, slow recovery, and COVID-era fluctuations.
  </p>
  {"<div class='chart-wide'><img src='data:image/png;base64," + imgs.get('snap_enrollment','') + "' alt='SNAP Enrollment'><div class='chart-caption'>Source: NY State Open Data &mdash; SNAP Caseload and Expenditures (district 26: Monroe County)</div></div>" if 'snap_enrollment' in imgs else ""}

  <!-- Charts: 2-column -->
  <p class="section-title">Food Insecurity &amp; Benefit Analysis</p>
  <p class="section-desc">
    USDA Atlas food insecurity rates and SNAP benefit-per-person, showing both the worsening
    insecurity picture and the outsized impact of COVID emergency policy.
  </p>
  <div class="charts-2col">
    {"<div class='chart-card'><img src='data:image/png;base64," + imgs.get('insecurity_rates','') + "' alt='Insecurity Rates'><div class='chart-caption'>Source: USDA Food Environment Atlas &mdash; Monroe County, FIPS 36055</div></div>" if 'insecurity_rates' in imgs else ""}
    {"<div class='chart-card'><img src='data:image/png;base64," + imgs.get('snap_benefits','') + "' alt='Benefit Per Person'><div class='chart-caption'>Source: NY State Open Data &mdash; monthly benefits divided by persons enrolled</div></div>" if 'snap_benefits' in imgs else ""}
  </div>

  <!-- Charts: households vs persons (wide) -->
  <p class="section-title">Households vs. People Enrolled</p>
  <p class="section-desc">
    The narrowing gap between households and persons on SNAP signals a shift toward
    more single-person households seeking assistance &mdash; a demographic change
    worth tracking for resource planning.
  </p>
  {"<div class='chart-wide'><img src='data:image/png;base64," + imgs.get('snap_households_persons','') + "' alt='Households vs Persons'><div class='chart-caption'>Source: NY State Open Data</div></div>" if 'snap_households_persons' in imgs else ""}

  <!-- Map -->
  <div class="map-section">
    <p class="section-title">Food Site Map &amp; SNAP Density</p>
    <p class="section-desc">
      Food pantries and missions across Monroe County, overlaid on zip code SNAP
      enrollment density. Click any marker for address and contact details.
    </p>
    {"<iframe class='map-frame' src='map.html'></iframe>" if map_path.exists() else "<p style='color:#DC2626'>map.html not found &mdash; run python viz/map.py</p>"}
  </div>

</div><!-- /content -->

<!-- ═══════════════════════════════════════════════════════ FOOTER -->
<div class="footer">
  <div class="sources">
    <strong style="color:#E5E7EB;">Data sources:</strong>
    USDA Food Environment Atlas &bull;
    NY State Open Data (SNAP Caseload &amp; Expenditures) &bull;
    FoodPantries.org &bull;
    U.S. Census Bureau ACS 5-Year Estimates &bull;
    OpenStreetMap / Nominatim
  </div>
  <div>
    Generated {s['generated']} &bull;
    Monroe County, NY (FIPS 36055) &bull;
    Built with Python, pandas, matplotlib, folium
  </div>
</div>

</body>
</html>"""

    out = OUTPUT / "report.html"
    out.write_text(html, encoding="utf-8")
    print(f"Report saved -> {out}")
    return out


if __name__ == "__main__":
    build_report()

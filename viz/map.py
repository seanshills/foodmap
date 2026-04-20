"""
FoodMap interactive map — Finger Lakes region food insecurity dashboard.

Layers:
  - SNAP participation rate choropleth (% of households) by zip code
  - County boundaries for all 9 Finger Lakes counties (labelled)
  - Food pantry / site markers (clustered)
  - Stats panel + title

Run:  python viz/map.py
"""

import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
load_dotenv()

sys.path.insert(0, str(Path(__file__).parent.parent))

import folium
from folium.plugins import MarkerCluster, MiniMap, Fullscreen
import requests
import db

OUTPUT = Path(__file__).parent.parent / "output"
OUTPUT.mkdir(exist_ok=True)

# ── Region config ─────────────────────────────────────────────────────────────
REGION_CENTER = [42.95, -77.55]
REGION_ZOOM   = 9

# Bounding box covering all 9 Finger Lakes counties (W, S, E, N)
REGION_BBOX = "-78.75,42.25,-76.45,43.55"

# All 9 Finger Lakes county FIPS -> display name
FINGER_LAKES_COUNTIES = {
    "36037": "Genesee County",
    "36051": "Livingston County",
    "36055": "Monroe County",
    "36069": "Ontario County",
    "36073": "Orleans County",
    "36099": "Seneca County",
    "36117": "Wayne County",
    "36121": "Wyoming County",
    "36123": "Yates County",
}

# ── Colours ───────────────────────────────────────────────────────────────────
COLOR_PANTRY  = "#DC2626"
COLOR_MISSION = "#7C3AED"
COLOR_CHURCH  = "#2563EB"


def site_color(name: str) -> str:
    n = (name or "").lower()
    if "mission" in n:                                   return COLOR_MISSION
    if "church" in n or "presbyterian" in n \
            or "sanctuary" in n or "cathedral" in n:     return COLOR_CHURCH
    return COLOR_PANTRY


# ── Geocoding ─────────────────────────────────────────────────────────────────
def geocode_nominatim(address: str) -> tuple:
    url     = "https://nominatim.openstreetmap.org/search"
    headers = {"User-Agent": "FoodMap-FingerLakes-Research/1.0"}
    try:
        resp = requests.get(url, params={"q": address, "format": "json", "limit": 1},
                            headers=headers, timeout=10)
        data = resp.json()
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception:
        pass
    return None, None


def ensure_geocoded() -> list[dict]:
    conn  = db.get_conn()
    sites = [dict(r) for r in conn.execute(
        "SELECT id, name, address, lat, lon, phone, type FROM food_sites ORDER BY name"
    ).fetchall()]

    needs = [s for s in sites if s["lat"] is None and s["address"]]
    if needs:
        print(f"Geocoding {len(needs)} sites via Nominatim...")
        for site in needs:
            lat, lon = geocode_nominatim(site["address"])
            if lat:
                print(f"  {site['name']}: {lat:.4f}, {lon:.4f}")
                conn.execute("UPDATE food_sites SET lat=?, lon=? WHERE id=?",
                             (lat, lon, site["id"]))
                site["lat"], site["lon"] = lat, lon
            else:
                print(f"  {site['name']}: could not geocode")
            time.sleep(1.1)
        conn.commit()
    else:
        print("All sites already geocoded.")

    return [dict(r) for r in conn.execute(
        "SELECT id, name, address, lat, lon, phone, type FROM food_sites ORDER BY name"
    ).fetchall()]


# ── Geographic data ───────────────────────────────────────────────────────────
def fetch_zip_geojson() -> dict | None:
    """Fetch all ZCTA boundaries within the Finger Lakes region bounding box."""
    print("Fetching Finger Lakes zip code boundaries...")
    url = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/"
           "tigerWMS_Current/MapServer/2/query")
    params = {
        "geometry":          REGION_BBOX,
        "geometryType":      "esriGeometryEnvelope",
        "spatialRel":        "esriSpatialRelIntersects",
        "inSR":              4326,
        "outFields":         "ZCTA5",
        "f":                 "geojson",
        "geometryPrecision": 4,
        "outSR":             4326,
    }
    try:
        resp = requests.get(url, params=params, timeout=30)
        if resp.ok:
            data = resp.json()
            if data.get("features"):
                print(f"  Got {len(data['features'])} zip boundaries.")
                return data
    except Exception as e:
        print(f"  WARNING: could not fetch zip boundaries: {e}")
    return None


def fetch_county_boundaries() -> dict | None:
    """Fetch all 9 Finger Lakes county outlines from public GeoJSON."""
    print("Fetching Finger Lakes county boundaries...")
    url = "https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json"
    try:
        resp = requests.get(url, timeout=30)
        data = resp.json()
        features = []
        for f in data["features"]:
            fips = f["id"]
            if fips in FINGER_LAKES_COUNTIES:
                # Embed county name for tooltip
                f["properties"]["county_name"] = FINGER_LAKES_COUNTIES[fips]
                features.append(f)
        if features:
            print(f"  Got {len(features)} county boundaries.")
            return {"type": "FeatureCollection", "features": features}
    except Exception as e:
        print(f"  WARNING: could not fetch county boundaries: {e}")
    return None


# ── SNAP participation rate by ZCTA ───────────────────────────────────────────
def snap_by_zcta(zip_geojson: dict) -> dict:
    """
    Pull SNAP participation rate (%) from ACS 5-year for every ZCTA in the region.
    B22010_002E = SNAP households / B22010_001E = total households.
    Queries in chunks of 400 to stay under Census API URL limits.
    Returns {zcta: rate_percent}.
    """
    if not zip_geojson:
        return {}

    zips = sorted({f["properties"].get("ZCTA5") for f in zip_geojson["features"]
                   if f["properties"].get("ZCTA5")})
    if not zips:
        return {}

    api_key = os.getenv("CENSUS_API_KEY")
    if not api_key:
        print("  No CENSUS_API_KEY — skipping SNAP rate layer.")
        return {}

    print(f"  Fetching ACS SNAP rate data for {len(zips)} ZCTAs...")
    url    = "https://api.census.gov/data/2022/acs/acs5"
    result = {}
    chunk_size = 400

    for i in range(0, len(zips), chunk_size):
        chunk = zips[i:i + chunk_size]
        params = {
            "get": "B22010_002E,B22010_001E",
            "for": f"zip code tabulation area:{','.join(chunk)}",
            "key": api_key,
        }
        try:
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            rows     = resp.json()
            header   = rows[0]
            snap_col = header.index("B22010_002E")
            tot_col  = header.index("B22010_001E")
            zcta_col = header.index("zip code tabulation area")
            for row in rows[1:]:
                zcta = row[zcta_col]
                try:
                    snap  = int(row[snap_col])
                    total = int(row[tot_col])
                    rate  = round(snap / total * 100, 1) if total > 0 and snap >= 0 else 0.0
                except (ValueError, TypeError):
                    rate = 0.0
                result[zcta] = rate
        except Exception as e:
            print(f"  WARNING: chunk {i}-{i+chunk_size} failed: {e}")

    valid = {k: v for k, v in result.items() if v > 0}
    if valid:
        print(f"  SNAP rates: {min(valid.values())}% - {max(valid.values())}% "
              f"across {len(valid)} ZCTAs.")
    return result


# ── Stats panel ───────────────────────────────────────────────────────────────
def stats_html(sites: list[dict]) -> str:
    conn = db.get_conn()

    # Sum SNAP persons across all Finger Lakes counties, most recent year
    snap_row = conn.execute("""
        SELECT SUM(value) as total, year FROM food_insecurity
        WHERE source='ny_open_data_snap' AND metric='snap_persons_avg'
          AND year = (SELECT MAX(year) FROM food_insecurity
                      WHERE source='ny_open_data_snap' AND metric='snap_persons_avg')
    """).fetchone()

    monroe_rate = conn.execute("""
        SELECT value FROM food_insecurity
        WHERE source='usda_atlas' AND metric='insecurity_rate_21_23'
    """).fetchone()

    enrolled = f"{int(snap_row['total']):,}" if snap_row and snap_row["total"] else "N/A"
    snap_year = int(snap_row["year"]) if snap_row and snap_row["year"] else ""
    rate     = f"{monroe_rate['value']}%" if monroe_rate else "N/A"
    n_sites  = sum(1 for s in sites if s["lat"])
    n_counties = len(FINGER_LAKES_COUNTIES)

    return f"""
    <div style="
        position: fixed; bottom: 30px; left: 30px; z-index: 1000;
        background: white; border-radius: 10px;
        box-shadow: 0 4px 20px rgba(0,0,0,0.18);
        padding: 16px 20px; min-width: 230px;
        font-family: 'Segoe UI', Arial, sans-serif; font-size: 13px;
    ">
        <div style="font-size:14px; font-weight:700; color:#1F2937; margin-bottom:2px;">
            Finger Lakes Food Insecurity
        </div>
        <div style="font-size:11px; color:#9CA3AF; margin-bottom:10px;">
            {n_counties} counties
        </div>
        <div style="display:flex; flex-direction:column; gap:7px;">
            <div>
                <span style="color:#6B7280; font-size:11px;">Monroe insecurity rate (2021-23)</span><br>
                <span style="font-size:20px; font-weight:700; color:#DC2626;">{rate}</span>
            </div>
            <div>
                <span style="color:#6B7280; font-size:11px;">Region on SNAP ({snap_year} avg/mo)</span><br>
                <span style="font-size:18px; font-weight:700; color:#2563EB;">{enrolled}</span>
            </div>
            <div>
                <span style="color:#6B7280; font-size:11px;">Food sites mapped</span><br>
                <span style="font-size:18px; font-weight:700; color:#16A34A;">{n_sites}</span>
            </div>
        </div>
        <div style="margin-top:10px; font-size:10px; color:#9CA3AF;">
            Sources: USDA Atlas, NY Open Data, 211 Lifeline
        </div>
    </div>
    """


# ── Popup card ────────────────────────────────────────────────────────────────
def popup_html(site: dict) -> str:
    phone    = site.get("phone") or "Not listed"
    addr     = site.get("address") or "Address not available"
    maps_url = f"https://maps.google.com/?q={requests.utils.quote(addr)}"
    return f"""
    <div style="font-family:'Segoe UI',Arial,sans-serif; min-width:200px; max-width:260px;">
        <div style="font-weight:700; font-size:14px; color:#1F2937; margin-bottom:6px;">
            {site['name']}
        </div>
        <div style="font-size:12px; color:#374151; margin-bottom:4px;">
            <b>Address:</b> {addr}
        </div>
        <div style="font-size:12px; color:#374151; margin-bottom:8px;">
            <b>Phone:</b> {phone}
        </div>
        <a href="{maps_url}" target="_blank"
           style="font-size:11px; color:#2563EB; text-decoration:none;">
            Open in Google Maps &rarr;
        </a>
    </div>
    """


# ── Build map ─────────────────────────────────────────────────────────────────
def build_map(sites: list[dict],
              zip_geojson:       dict | None,
              county_boundaries: dict | None) -> folium.Map:

    m = folium.Map(location=REGION_CENTER, zoom_start=REGION_ZOOM,
                   tiles="CartoDB positron", control_scale=True)

    Fullscreen(position="topright").add_to(m)
    MiniMap(toggle_display=True, position="bottomright").add_to(m)

    # ── Zip choropleth ────────────────────────────────────────────────────
    if zip_geojson and zip_geojson.get("features"):
        snap_data  = snap_by_zcta(zip_geojson)
        snap_pairs = [[zcta, rate] for zcta, rate in snap_data.items()]

        folium.Choropleth(
            geo_data=zip_geojson,
            data=snap_pairs,
            columns=[0, 1],
            key_on="feature.properties.ZCTA5",
            fill_color="YlOrRd",
            fill_opacity=0.60,
            line_opacity=0.25,
            line_weight=0.5,
            legend_name="SNAP Participation Rate % of Households (ACS 2022)",
            name="SNAP participation rate by ZIP",
            nan_fill_color="#e5e7eb",
            nan_fill_opacity=0.3,
        ).add_to(m)

        # Inject rate into feature properties for tooltip
        for feature in zip_geojson["features"]:
            zcta = feature["properties"].get("ZCTA5", "")
            rate = snap_data.get(zcta)
            feature["properties"]["snap_rate"] = f"{rate}%" if rate is not None else "N/A"

        folium.GeoJson(
            zip_geojson,
            style_function=lambda _: {"fillOpacity": 0, "weight": 0},
            tooltip=folium.GeoJsonTooltip(
                fields=["ZCTA5", "snap_rate"],
                aliases=["ZIP:", "SNAP rate:"],
                sticky=False,
            ),
            name="ZIP labels",
        ).add_to(m)

    # ── County boundaries ─────────────────────────────────────────────────
    if county_boundaries:
        folium.GeoJson(
            county_boundaries,
            name="County boundaries",
            style_function=lambda _: {
                "fillOpacity": 0,
                "color":       "#1E40AF",
                "weight":      2.2,
                "dashArray":   "5 3",
            },
            highlight_function=lambda _: {
                "fillOpacity": 0.08,
                "fillColor":   "#1E40AF",
                "weight":      3,
                "color":       "#1E40AF",
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["county_name"],
                aliases=[""],
                style="font-weight:700; font-size:13px;",
                sticky=False,
            ),
        ).add_to(m)

    # ── Food site markers ─────────────────────────────────────────────────
    cluster = MarkerCluster(name="Food sites", show=True)
    placed  = 0
    for site in sites:
        if not site["lat"]:
            continue
        color = site_color(site["name"])
        folium.Marker(
            location=[site["lat"], site["lon"]],
            popup=folium.Popup(popup_html(site), max_width=280),
            tooltip=site["name"],
            icon=folium.Icon(
                color="red"    if color == COLOR_PANTRY  else
                      "purple" if color == COLOR_MISSION else "blue",
                icon="cutlery", prefix="fa",
            ),
        ).add_to(cluster)
        placed += 1
    cluster.add_to(m)
    print(f"  Placed {placed} site markers.")

    # ── Stats panel + title ───────────────────────────────────────────────
    m.get_root().html.add_child(folium.Element(stats_html(sites)))
    m.get_root().html.add_child(folium.Element("""
    <div style="
        position:fixed; top:10px; left:50%; transform:translateX(-50%);
        z-index:1000; background:white; border-radius:8px;
        box-shadow:0 2px 12px rgba(0,0,0,0.15);
        padding:8px 22px;
        font-family:'Segoe UI',Arial,sans-serif;
        font-size:15px; font-weight:700; color:#1F2937;
        pointer-events:none; white-space:nowrap;
    ">
        Finger Lakes Region &mdash; Food Insecurity Map
    </div>
    """))

    folium.LayerControl(collapsed=False).add_to(m)
    return m


# ── Main ──────────────────────────────────────────────────────────────────────
def run() -> Path:
    print("Building Finger Lakes interactive map...")

    sites              = ensure_geocoded()
    zip_geojson        = fetch_zip_geojson()
    county_boundaries  = fetch_county_boundaries()
    m                  = build_map(sites, zip_geojson, county_boundaries)

    out = OUTPUT / "map.html"
    m.save(str(out))
    print(f"  Saved -> {out}")
    return out


if __name__ == "__main__":
    run()

"""
Food site locator — scrapes foodpantries.org for food pantry, soup kitchen,
and food bank locations in Monroe County, NY.

No API key required. Listings are embedded as JSON-LD structured data,
which is far more reliable than parsing raw HTML.

If a Google Maps API key is provided, addresses are geocoded to lat/lon.
"""

import json
import time

import requests
from bs4 import BeautifulSoup

import db

# Monroe County page has more listings than city-specific pages
SOURCES = [
    "https://www.foodpantries.org/co/ny-monroe",
    "https://www.foodpantries.org/ci/ny-rochester",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0 Safari/537.36"
    )
}


def parse_jsonld_sites(html: str, source_url: str) -> list[dict]:
    """Extract food site records from JSON-LD <script> blocks."""
    soup = BeautifulSoup(html, "lxml")
    sites = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string)
        except (json.JSONDecodeError, TypeError):
            continue

        # We only want LocalBusiness entries that have an address
        if data.get("@type") != "LocalBusiness":
            continue
        addr = data.get("address", {})
        if not addr:
            continue

        street = addr.get("streetAddress", "").strip()
        city = addr.get("addressLocality", "").strip()
        state = addr.get("addressRegion", "").strip()
        zip_code = addr.get("postalCode", "").strip()
        full_address = f"{street}, {city}, {state} {zip_code}".strip(", ")

        sites.append({
            "name": data.get("name", "").strip(),
            "address": full_address,
            "zip_code": zip_code,
            "phone": data.get("telephone", "").strip(),
            "type": "pantry",
            "source": source_url,
        })

    return sites


def fetch_site_list() -> list[dict]:
    all_sites = []
    seen_names = set()

    for url in SOURCES:
        print(f"Fetching food sites from {url} ...")
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
        except requests.RequestException as e:
            print(f"  WARNING: could not fetch {url}: {e}")
            continue

        sites = parse_jsonld_sites(resp.text, url)
        new = [s for s in sites if s["name"] not in seen_names]
        seen_names.update(s["name"] for s in new)
        all_sites.extend(new)
        print(f"  Found {len(new)} new sites.")

    print(f"Total unique sites: {len(all_sites)}")
    return all_sites


def geocode_address(address: str, api_key: str) -> tuple:
    """Use Google Maps Geocoding API to get lat/lon. Returns (None, None) if not found."""
    if not address or not api_key:
        return None, None
    url = "https://maps.googleapis.com/maps/api/geocode/json"
    try:
        resp = requests.get(url, params={"address": address, "key": api_key}, timeout=10)
        data = resp.json()
        if data.get("status") == "OK":
            loc = data["results"][0]["geometry"]["location"]
            return loc["lat"], loc["lng"]
    except requests.RequestException:
        pass
    return None, None


def store_sites(sites: list[dict], google_api_key: str = None) -> int:
    rows_written = 0
    with db.get_conn() as conn:
        for site in sites:
            lat, lon = None, None
            if google_api_key and site.get("address"):
                lat, lon = geocode_address(site["address"], google_api_key)
                time.sleep(0.1)  # stay under free tier rate limit

            try:
                conn.execute(
                    """
                    INSERT INTO food_sites (name, type, address, lat, lon, zip_code, phone, source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(name, address) DO UPDATE SET
                        lat=excluded.lat,
                        lon=excluded.lon,
                        fetched_at=datetime('now')
                    """,
                    (site["name"], site.get("type"), site.get("address"),
                     lat, lon, site.get("zip_code"), site.get("phone"), site.get("source")),
                )
                rows_written += 1
            except Exception as e:
                print(f"  Skipping '{site['name']}': {e}")

    print(f"Food sites: wrote {rows_written} rows.")
    return rows_written


def run(google_api_key: str = None) -> None:
    sites = fetch_site_list()
    store_sites(sites, google_api_key)


if __name__ == "__main__":
    import os
    from dotenv import load_dotenv
    load_dotenv()
    db.init_db()
    run(google_api_key=os.getenv("GOOGLE_MAPS_API_KEY"))

"""
211 Lifeline scraper — Monroe County food pantry directory.

Source: https://211lifeline.org (Rochester/Finger Lakes 211 service)
Coverage: 83 Monroe County pantries with name, address, phone, hours.

Approach:
  1. Paginate the Monroe County pantry listing page
  2. Collect all detail-page URLs
  3. Scrape each detail page for structured contact info
"""

import time
import re
import requests
from bs4 import BeautifulSoup
import db

BASE_URL    = "https://211lifeline.org"
LIST_URL    = BASE_URL + "/categories.php"
DETAIL_URL  = BASE_URL + "/detail.php"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0 Safari/537.36"
    )
}

LIST_PARAMS = {
    "cat":   "Pantries",
    "tax":   "HH-0500.0500",
    "county[]": "MON",
}


def fetch_listing_page(page: int) -> list[dict]:
    """Return list of {name, detail_url} from one listing page."""
    params = {**LIST_PARAMS, "s": page}
    resp = requests.get(LIST_URL, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    results = []
    seen_ids = set()
    # hrefs look like: detail.php?&cat=...&id=7338283
    for a in soup.find_all("a", href=lambda h: h and "detail.php" in h and "id=" in h):
        name = a.get_text(strip=True)
        href = a["href"]
        # Extract the id param to deduplicate
        id_part = next((p for p in href.split("&") if p.startswith("id=")), None)
        if not id_part or not name:
            continue
        pantry_id = id_part.split("=")[1]
        if pantry_id in seen_ids:
            continue
        seen_ids.add(pantry_id)
        full_url = BASE_URL + "/" + href.lstrip("/")
        results.append({"name": name, "detail_url": full_url})
    return results


def collect_all_detail_urls() -> list[dict]:
    """Paginate listing until no more results."""
    all_items = []
    seen_urls = set()
    page = 1
    while True:
        items = fetch_listing_page(page)
        new = [i for i in items if i["detail_url"] not in seen_urls]
        if not new:
            break
        seen_urls.update(i["detail_url"] for i in new)
        all_items.extend(new)
        print(f"  Page {page}: {len(new)} new listings (total {len(all_items)})")
        page += 1
        time.sleep(0.5)
    return all_items


def scrape_detail(item: dict) -> dict:
    """Fetch a detail page and extract address, phone, hours."""
    resp = requests.get(item["detail_url"], headers=HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    site = {
        "name":    item["name"],
        "address": None,
        "phone":   None,
        "hours":   None,
        "source":  "211lifeline",
        "type":    "pantry",
    }

    # Phone — look for tel: links first
    tel_link = soup.select_one("a[href^='tel:']")
    if tel_link:
        site["phone"] = tel_link.get_text(strip=True)

    # Address — look for the address block; 211 puts it in a <p> near "Address"
    full_text = soup.get_text(separator="\n")
    lines = [l.strip() for l in full_text.splitlines() if l.strip()]

    # Find address by looking for lines that contain NY + zip pattern
    addr_lines = []
    for i, line in enumerate(lines):
        if re.search(r'\bNY\b.*\d{5}', line) or re.search(r'\d{5}', line):
            # Grab the line before (street) and this line (city/state/zip)
            if i > 0 and not lines[i-1].startswith("http"):
                addr_lines = [lines[i-1], line]
            else:
                addr_lines = [line]
            break

    if addr_lines:
        site["address"] = ", ".join(addr_lines)

    # Hours — look for "Hours" keyword proximity
    for i, line in enumerate(lines):
        if "hour" in line.lower() or "open" in line.lower():
            hour_chunks = []
            for j in range(i+1, min(i+6, len(lines))):
                if lines[j] and not lines[j].startswith("http"):
                    hour_chunks.append(lines[j])
                    if len(hour_chunks) >= 3:
                        break
            if hour_chunks:
                site["hours"] = " | ".join(hour_chunks)
            break

    return site


def store_sites(sites: list[dict]) -> int:
    rows_written = 0
    with db.get_conn() as conn:
        # Add hours column if it doesn't exist yet
        try:
            conn.execute("ALTER TABLE food_sites ADD COLUMN hours TEXT")
        except Exception:
            pass  # column already exists

        for site in sites:
            if not site.get("address"):
                continue
            try:
                conn.execute(
                    """
                    INSERT INTO food_sites (name, type, address, phone, source, hours)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(name, address) DO UPDATE SET
                        phone=excluded.phone,
                        hours=excluded.hours,
                        fetched_at=datetime('now')
                    """,
                    (site["name"], site["type"], site["address"],
                     site.get("phone"), site["source"], site.get("hours")),
                )
                rows_written += 1
            except Exception as e:
                print(f"  Skipping '{site['name']}': {e}")
    return rows_written


def run() -> None:
    print("Scraping 211 Lifeline Monroe County pantry directory...")
    items = collect_all_detail_urls()
    print(f"Found {len(items)} listings. Fetching detail pages...")

    sites = []
    for i, item in enumerate(items, 1):
        try:
            site = scrape_detail(item)
            sites.append(site)
            if i % 10 == 0:
                print(f"  Scraped {i}/{len(items)}...")
        except Exception as e:
            print(f"  Error on {item['name']}: {e}")
        time.sleep(0.4)

    rows = store_sites(sites)
    print(f"211 Lifeline: stored {rows} pantries.")


if __name__ == "__main__":
    db.init_db()
    run()

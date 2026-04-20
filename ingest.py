"""
Master ingest script — runs all scrapers in sequence.
Run this to populate or refresh the local SQLite database.

Usage:
    python ingest.py              # run all scrapers
    python ingest.py --skip-sites # skip the food-site scraper
"""

import argparse
import os
from dotenv import load_dotenv

import db
from scrapers import usda_atlas, feeding_america, ny_open_data, food_sites, census

load_dotenv()


def main(skip_sites: bool = False) -> None:
    db.init_db()

    print("\n=== USDA Food Environment Atlas ===")
    try:
        usda_atlas.run()
    except Exception as e:
        print(f"  ERROR: {e}")

    print("\n=== Feeding America Map the Meal Gap ===")
    try:
        feeding_america.run()
    except Exception as e:
        print(f"  ERROR: {e}")

    print("\n=== NY State SNAP Data ===")
    try:
        ny_open_data.run()
    except Exception as e:
        print(f"  ERROR: {e}")

    print("\n=== Census Tract Data ===")
    try:
        census.run()
    except Exception as e:
        print(f"  ERROR: {e}")

    if not skip_sites:
        print("\n=== Food Sites (pantries, banks, soup kitchens) ===")
        try:
            food_sites.run(google_api_key=os.getenv("GOOGLE_MAPS_API_KEY"))
        except Exception as e:
            print(f"  ERROR: {e}")

    print("\nIngest complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FoodMap data ingest")
    parser.add_argument(
        "--skip-sites", action="store_true",
        help="Skip the food site scraper (useful when no Google API key)"
    )
    args = parser.parse_args()
    main(skip_sites=args.skip_sites)

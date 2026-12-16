"""Download the 9 Olist Brazilian E-Commerce CSV files from a public GitHub mirror."""

from pathlib import Path
import requests

BASE_RAW_URL = (
    "https://raw.githubusercontent.com/anggid/"
    "Brazilian-E-Commerce-Public-Dataset-by-Olist/main"
)

OLIST_FILES = [
    "olist_customers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
]


def download_olist_csvs(raw_dir: Path, timeout: int = 120) -> list[Path]:
    """Download all 9 Olist CSV files into raw_dir if not already present."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[Path] = []

    for filename in OLIST_FILES:
        dest = raw_dir / filename
        if dest.exists() and dest.stat().st_size > 0:
            print(f"[SKIP] {filename} already exists ({dest.stat().st_size:,} bytes)")
            downloaded.append(dest)
            continue

        url = f"{BASE_RAW_URL}/{filename}"
        print(f"[GET]  Downloading {filename}...")
        with requests.get(url, stream=True, timeout=timeout) as resp:
            resp.raise_for_status()
            with open(dest, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        fh.write(chunk)
        print(f"[DONE] {filename} ({dest.stat().st_size:,} bytes)")
        downloaded.append(dest)

    return downloaded


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    download_olist_csvs(project_root / "data" / "raw")

"""Build normalized, indexed SQLite warehouse (olist.db) from Olist CSV files."""

import sqlite3
from pathlib import Path
import pandas as pd

DDL_STATEMENTS = """
PRAGMA foreign_keys = OFF;

DROP TABLE IF EXISTS order_reviews;
DROP TABLE IF EXISTS order_payments;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS sellers;
DROP TABLE IF EXISTS customers;
DROP TABLE IF EXISTS category_translation;
DROP TABLE IF EXISTS dim_geolocation;

CREATE TABLE category_translation (
    product_category_name TEXT PRIMARY KEY,
    product_category_name_english TEXT NOT NULL
);

CREATE TABLE dim_geolocation (
    geolocation_zip_code_prefix TEXT PRIMARY KEY,
    avg_lat REAL,
    avg_lng REAL,
    geolocation_city TEXT,
    geolocation_state TEXT
);

CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    customer_unique_id TEXT NOT NULL,
    customer_zip_code_prefix TEXT,
    customer_city TEXT,
    customer_state TEXT
);

CREATE TABLE sellers (
    seller_id TEXT PRIMARY KEY,
    seller_zip_code_prefix TEXT,
    seller_city TEXT,
    seller_state TEXT
);

CREATE TABLE products (
    product_id TEXT PRIMARY KEY,
    product_category_name TEXT,
    product_name_lenght REAL,
    product_description_lenght REAL,
    product_photos_qty REAL,
    product_weight_g REAL,
    product_length_cm REAL,
    product_height_cm REAL,
    product_width_cm REAL
);

CREATE TABLE orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    order_status TEXT NOT NULL,
    order_purchase_timestamp TEXT NOT NULL,
    order_approved_at TEXT,
    order_delivered_carrier_date TEXT,
    order_delivered_customer_date TEXT,
    order_estimated_delivery_date TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE order_items (
    order_id TEXT NOT NULL,
    order_item_id INTEGER NOT NULL,
    product_id TEXT NOT NULL,
    seller_id TEXT NOT NULL,
    shipping_limit_date TEXT,
    price REAL NOT NULL,
    freight_value REAL NOT NULL,
    PRIMARY KEY (order_id, order_item_id),
    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id),
    FOREIGN KEY (seller_id) REFERENCES sellers(seller_id)
);

CREATE TABLE order_payments (
    order_id TEXT NOT NULL,
    payment_sequential INTEGER NOT NULL,
    payment_type TEXT NOT NULL,
    payment_installments INTEGER NOT NULL,
    payment_value REAL NOT NULL,
    PRIMARY KEY (order_id, payment_sequential),
    FOREIGN KEY (order_id) REFERENCES orders(order_id)
);

CREATE TABLE order_reviews (
    review_id TEXT NOT NULL,
    order_id TEXT NOT NULL,
    review_score INTEGER NOT NULL,
    review_comment_title TEXT,
    review_comment_message TEXT,
    review_creation_date TEXT,
    review_answer_timestamp TEXT,
    PRIMARY KEY (review_id, order_id),
    FOREIGN KEY (order_id) REFERENCES orders(order_id)
);

PRAGMA foreign_keys = ON;
"""

INDEX_STATEMENTS = """
CREATE INDEX IF NOT EXISTS idx_customers_unique ON customers(customer_unique_id);
CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_status_purchase ON orders(order_status, order_purchase_timestamp);
CREATE INDEX IF NOT EXISTS idx_order_items_seller ON order_items(seller_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product ON order_items(product_id);
CREATE INDEX IF NOT EXISTS idx_order_payments_order ON order_payments(order_id);
CREATE INDEX IF NOT EXISTS idx_order_reviews_order ON order_reviews(order_id);
"""


def _load_clean_csv(path: Path, dtype_overrides: dict | None = None) -> pd.DataFrame:
    return pd.read_csv(path, dtype=dtype_overrides)


def build_sqlite_warehouse(raw_dir: Path, db_path: Path) -> dict[str, int]:
    """Ingest Olist CSVs from raw_dir into a normalized, indexed SQLite database."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    zip_dtype = {
        "customer_zip_code_prefix": str,
        "seller_zip_code_prefix": str,
        "geolocation_zip_code_prefix": str,
    }

    trans_df = _load_clean_csv(raw_dir / "product_category_name_translation.csv").drop_duplicates(
        subset=["product_category_name"]
    )

    geo_df = _load_clean_csv(raw_dir / "olist_geolocation_dataset.csv", zip_dtype)
    geo_agg = (
        geo_df.groupby("geolocation_zip_code_prefix", as_index=False)
        .agg(
            avg_lat=("geolocation_lat", "mean"),
            avg_lng=("geolocation_lng", "mean"),
            geolocation_city=("geolocation_city", "first"),
            geolocation_state=("geolocation_state", "first"),
        )
    )

    customers_df = _load_clean_csv(raw_dir / "olist_customers_dataset.csv", zip_dtype).drop_duplicates(
        subset=["customer_id"]
    )
    sellers_df = _load_clean_csv(raw_dir / "olist_sellers_dataset.csv", zip_dtype).drop_duplicates(
        subset=["seller_id"]
    )
    products_df = _load_clean_csv(raw_dir / "olist_products_dataset.csv").drop_duplicates(
        subset=["product_id"]
    )
    orders_df = _load_clean_csv(raw_dir / "olist_orders_dataset.csv").drop_duplicates(
        subset=["order_id"]
    )
    items_df = _load_clean_csv(raw_dir / "olist_order_items_dataset.csv").drop_duplicates(
        subset=["order_id", "order_item_id"]
    )
    payments_df = _load_clean_csv(raw_dir / "olist_order_payments_dataset.csv").drop_duplicates(
        subset=["order_id", "payment_sequential"]
    )
    reviews_df = _load_clean_csv(raw_dir / "olist_order_reviews_dataset.csv").drop_duplicates(
        subset=["review_id", "order_id"]
    )

    tables = {
        "category_translation": trans_df,
        "dim_geolocation": geo_agg,
        "customers": customers_df,
        "sellers": sellers_df,
        "products": products_df,
        "orders": orders_df,
        "order_items": items_df,
        "order_payments": payments_df,
        "order_reviews": reviews_df,
    }

    row_counts: dict[str, int] = {}
    with sqlite3.connect(db_path) as conn:
        conn.executescript(DDL_STATEMENTS)
        for table_name, df in tables.items():
            df.to_sql(table_name, conn, if_exists="append", index=False)
            row_counts[table_name] = len(df)
        conn.executescript(INDEX_STATEMENTS)
        conn.commit()

    return row_counts


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    counts = build_sqlite_warehouse(root / "data" / "raw", root / "data" / "olist.db")
    for tbl, cnt in counts.items():
        print(f"{tbl:24s}: {cnt:>9,d} rows")

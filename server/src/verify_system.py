"""Standalone data-integrity verification script for Flagship 1 (no pytest dependency)."""

import gc
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
import pandas as pd

from src.ingest_sqlite import build_sqlite_warehouse
from src.sql_views import apply_sql_views
from src.analyze_marketplace import compute_iqr_bounds, verify_reconciliation

SERVER_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = SERVER_ROOT / "data" / "sample"
SQL_DIR = SERVER_ROOT / "sql"


def run_verification() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / "sample_olist.db"
        build_sqlite_warehouse(SAMPLE_DIR, db_path)
        apply_sql_views(db_path, SQL_DIR)

        with closing(sqlite3.connect(db_path)) as conn:
            for table in (
                "orders",
                "customers",
                "order_items",
                "order_payments",
                "order_reviews",
                "sellers",
                "products",
                "category_translation",
                "dim_geolocation",
            ):
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                assert count > 0, f"Expected non-empty table: {table}"

            recon = verify_reconciliation(conn)
            assert recon["orders_match"] is True
            assert recon["payments_match"] is True
            assert recon["items_match"] is True

            orphan_orders = conn.execute(
                "SELECT COUNT(*) FROM orders o LEFT JOIN customers c ON o.customer_id = c.customer_id WHERE c.customer_id IS NULL"
            ).fetchone()[0]
            orphan_items = conn.execute(
                "SELECT COUNT(*) FROM order_items oi LEFT JOIN orders o ON oi.order_id = o.order_id WHERE o.order_id IS NULL"
            ).fetchone()[0]
            assert orphan_orders == 0
            assert orphan_items == 0

            delivered = conn.execute("SELECT COUNT(*) FROM v_order_sla_decomp").fetchone()[0]
            seq_rows = conn.execute("SELECT COUNT(*) FROM v_buyer_order_sequences").fetchone()[0]
            repeat_buyers = conn.execute(
                "SELECT COUNT(DISTINCT customer_unique_id) FROM v_buyer_order_sequences WHERE lifetime_delivered_orders >= 2"
            ).fetchone()[0]
            non_delivered = conn.execute(
                "SELECT COUNT(*) FROM v_order_sla_decomp WHERE order_status != 'delivered'"
            ).fetchone()[0]
            assert delivered > 0
            assert delivered == seq_rows
            assert repeat_buyers > 0
            assert non_delivered == 0
        gc.collect()

    stats = compute_iqr_bounds(pd.Series([1.0, 2.0, 2.5, 3.0, 3.5, 4.0, 25.0]))
    assert stats["upper_outlier_count"] == 1
    assert stats["skewness"] > 1.0
    print("[PASS] All Flagship 1 SQLite, reconciliation, view, and IQR checks passed.")


if __name__ == "__main__":
    run_verification()

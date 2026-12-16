"""Apply modular SQL analytical views to an existing Olist SQLite database."""

import sqlite3
from pathlib import Path

SQL_FILES = (
    "01_order_sla_decomp.sql",
    "02_seller_cohort_views.sql",
)


def apply_sql_views(db_path: Path, sql_dir: Path) -> list[str]:
    """Execute SQL view scripts in order and return created view names."""
    with sqlite3.connect(db_path) as conn:
        for filename in SQL_FILES:
            script = (sql_dir / filename).read_text(encoding="utf-8")
            conn.executescript(script)
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'view' ORDER BY name"
        ).fetchall()
        conn.commit()
    return [row[0] for row in rows]


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    views = apply_sql_views(root / "data" / "olist.db", root / "sql")
    print("Created SQL views:", ", ".join(views))

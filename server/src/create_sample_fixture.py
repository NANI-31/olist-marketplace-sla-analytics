"""Extract a deterministic ~500-order relational fixture into data/sample/ for CI tests."""

from pathlib import Path
import pandas as pd


def create_sample_fixture(raw_dir: Path, sample_dir: Path, n_orders: int = 500) -> None:
    sample_dir.mkdir(parents=True, exist_ok=True)

    orders = pd.read_csv(raw_dir / "olist_orders_dataset.csv")
    # Stratified sample across statuses + repeat buyers if present
    customers = pd.read_csv(
        raw_dir / "olist_customers_dataset.csv",
        dtype={"customer_zip_code_prefix": str},
    )
    merged = orders.merge(customers[["customer_id", "customer_unique_id"]], on="customer_id")
    repeat_ids = merged["customer_unique_id"].value_counts()
    repeat_buyers = repeat_ids[repeat_ids >= 2].index[:60]

    repeat_orders = merged[merged["customer_unique_id"].isin(repeat_buyers)]["order_id"]
    remaining_n = max(0, n_orders - len(repeat_orders))
    other_orders = (
        orders[~orders["order_id"].isin(repeat_orders)]
        .sample(n=min(remaining_n, len(orders)), random_state=42)["order_id"]
    )
    selected_order_ids = set(pd.concat([repeat_orders, other_orders]).tolist())

    orders_sub = orders[orders["order_id"].isin(selected_order_ids)]
    customers_sub = customers[customers["customer_id"].isin(orders_sub["customer_id"])]

    items = pd.read_csv(raw_dir / "olist_order_items_dataset.csv")
    items_sub = items[items["order_id"].isin(selected_order_ids)]

    payments = pd.read_csv(raw_dir / "olist_order_payments_dataset.csv")
    payments_sub = payments[payments["order_id"].isin(selected_order_ids)]

    reviews = pd.read_csv(raw_dir / "olist_order_reviews_dataset.csv")
    reviews_sub = reviews[reviews["order_id"].isin(selected_order_ids)]

    sellers = pd.read_csv(
        raw_dir / "olist_sellers_dataset.csv",
        dtype={"seller_zip_code_prefix": str},
    )
    sellers_sub = sellers[sellers["seller_id"].isin(items_sub["seller_id"])]

    products = pd.read_csv(raw_dir / "olist_products_dataset.csv")
    products_sub = products[products["product_id"].isin(items_sub["product_id"])]

    trans = pd.read_csv(raw_dir / "product_category_name_translation.csv")

    geo = pd.read_csv(
        raw_dir / "olist_geolocation_dataset.csv",
        dtype={"geolocation_zip_code_prefix": str},
    )
    needed_zips = set(customers_sub["customer_zip_code_prefix"].dropna()) | set(
        sellers_sub["seller_zip_code_prefix"].dropna()
    )
    geo_sub = geo[geo["geolocation_zip_code_prefix"].isin(needed_zips)].drop_duplicates(
        subset=["geolocation_zip_code_prefix"]
    )

    outputs = {
        "olist_orders_dataset.csv": orders_sub,
        "olist_customers_dataset.csv": customers_sub,
        "olist_order_items_dataset.csv": items_sub,
        "olist_order_payments_dataset.csv": payments_sub,
        "olist_order_reviews_dataset.csv": reviews_sub,
        "olist_sellers_dataset.csv": sellers_sub,
        "olist_products_dataset.csv": products_sub,
        "product_category_name_translation.csv": trans,
        "olist_geolocation_dataset.csv": geo_sub,
    }
    for name, df in outputs.items():
        df.to_csv(sample_dir / name, index=False)
        print(f"[SAMPLE] {name}: {len(df):,} rows")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    create_sample_fixture(root / "data" / "raw", root / "data" / "sample")

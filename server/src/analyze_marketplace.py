"""Run end-to-end Olist SQL, Cohort, Skewness, IQR, Excel, and Chart generation."""

import json
import shutil
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
import pandas as pd


def compute_iqr_bounds(series: pd.Series) -> dict[str, float]:
    """Compute Q1, median, Q3, IQR, upper fence, P90, P99, and skewness."""
    clean = series.dropna()
    q1 = float(clean.quantile(0.25))
    median = float(clean.quantile(0.50))
    q3 = float(clean.quantile(0.75))
    iqr = q3 - q1
    upper_fence = q3 + 1.5 * iqr
    lower_fence = q1 - 1.5 * iqr
    outlier_mask = clean > upper_fence
    return {
        "count": int(len(clean)),
        "mean": round(float(clean.mean()), 3),
        "q1": round(q1, 3),
        "median": round(median, 3),
        "q3": round(q3, 3),
        "iqr": round(iqr, 3),
        "lower_fence": round(lower_fence, 3),
        "upper_fence": round(upper_fence, 3),
        "p90": round(float(clean.quantile(0.90)), 3),
        "p99": round(float(clean.quantile(0.99)), 3),
        "skewness": round(float(clean.skew()), 3),
        "upper_outlier_count": int(outlier_mask.sum()),
        "upper_outlier_pct": round(float(100.0 * outlier_mask.mean()), 2),
    }


def verify_reconciliation(conn: sqlite3.Connection) -> dict[str, float | bool]:
    """Verify zero join inflation between raw tables and v_order_fact_clean / mart_order_fact."""
    raw_orders = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    raw_items_price, raw_items_freight = conn.execute(
        "SELECT ROUND(SUM(price), 2), ROUND(SUM(freight_value), 2) FROM order_items"
    ).fetchone()
    raw_payments = conn.execute(
        "SELECT ROUND(SUM(payment_value), 2) FROM order_payments"
    ).fetchone()[0]

    fact_orders, fact_items_price, fact_items_freight, fact_payments = conn.execute(
        """
        SELECT
            COUNT(*),
            ROUND(SUM(total_item_price), 2),
            ROUND(SUM(total_freight_value), 2),
            ROUND(SUM(total_payment_value), 2)
        FROM mart_order_fact
        """
    ).fetchone()

    return {
        "raw_orders": int(raw_orders),
        "fact_orders": int(fact_orders),
        "raw_items_price": float(raw_items_price or 0.0),
        "fact_items_price": float(fact_items_price or 0.0),
        "raw_items_freight": float(raw_items_freight or 0.0),
        "fact_items_freight": float(fact_items_freight or 0.0),
        "raw_payments": float(raw_payments or 0.0),
        "fact_payments": float(fact_payments or 0.0),
        "orders_match": raw_orders == fact_orders,
        "payments_match": abs((raw_payments or 0.0) - (fact_payments or 0.0)) < 0.05,
        "items_match": abs((raw_items_price or 0.0) - (fact_items_price or 0.0)) < 0.05,
    }


def build_monthly_cohort_matrix(buyer_seq_df: pd.DataFrame, max_offset: int = 6) -> pd.DataFrame:
    """Compute monthly buyer retention matrix (%) using acquisition_month and purchase_month."""
    df = buyer_seq_df[["acquisition_month", "purchase_month", "customer_unique_id"]].copy()
    acq_ym = df["acquisition_month"].str.split("-", expand=True).astype(int)
    pur_ym = df["purchase_month"].str.split("-", expand=True).astype(int)
    df["cohort_offset"] = (pur_ym[0] - acq_ym[0]) * 12 + (pur_ym[1] - acq_ym[1])

    cohort_counts = (
        df[df["cohort_offset"].between(0, max_offset)]
        .groupby(["acquisition_month", "cohort_offset"])["customer_unique_id"]
        .nunique()
        .unstack(fill_value=0)
    )
    if 0 not in cohort_counts.columns:
        return pd.DataFrame()

    cohort_sizes = cohort_counts[0].replace(0, np.nan)
    retention_pct = cohort_counts.divide(cohort_sizes, axis=0) * 100.0
    # Focus on mature cohorts with >= 200 buyers so heatmap is readable
    mature_mask = cohort_counts[0] >= 200
    if mature_mask.any():
        retention_pct = retention_pct.loc[mature_mask]
    retention_pct.insert(0, "cohort_buyers", cohort_counts.loc[retention_pct.index, 0])
    return retention_pct.round(2)


def generate_charts(
    monthly_df: pd.DataFrame,
    sla_tier_df: pd.DataFrame,
    cohort_matrix: pd.DataFrame,
    category_df: pd.DataFrame,
    sla_df: pd.DataFrame,
    figures_dir: Path,
) -> list[str]:
    """Generate 4 high-resolution Matplotlib charts and return filenames."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "figure.facecolor": "#ffffff",
        "axes.facecolor": "#f8fafc",
        "axes.edgecolor": "#cbd5e1",
        "axes.grid": True,
        "grid.color": "#e2e8f0",
        "grid.linestyle": "--",
        "grid.alpha": 0.7,
        "font.size": 10,
    })

    saved: list[str] = []

    # 1. Monthly OTDR + Rolling 3M vs Delivered GMV
    m_plot = monthly_df[monthly_df["delivered_orders"] >= 100].copy()
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True, gridspec_kw={"height_ratios": [1.2, 1]})
    ax1.plot(m_plot["purchase_month"], m_plot["otdr_pct"], marker="o", linewidth=2, color="#0f766e", label="Monthly OTDR (%)")
    ax1.plot(m_plot["purchase_month"], m_plot["rolling_3m_otdr_pct"], linestyle="--", linewidth=2, color="#0284c7", label="3-Month Rolling OTDR (%)")
    ax1.set_ylabel("On-Time Delivery Rate (%)")
    ax1.set_title("Olist Marketplace Delivery Reliability (OTDR) & Monthly GMV", fontweight="bold", pad=10)
    ax1.legend(loc="lower left")

    ax2.bar(m_plot["purchase_month"], m_plot["total_gmv"] / 1000.0, color="#334155", alpha=0.85)
    ax2.set_ylabel("Delivered GMV (R$ Thousands)")
    ax2.set_xlabel("Purchase Month")
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    p1 = figures_dir / "01_monthly_otdr_and_gmv.png"
    fig.savefig(p1, dpi=160)
    plt.close(fig)
    saved.append(p1.name)

    # 2. First-Order SLA Impact on 1-Star Reviews & Repeat Purchase Rate
    order_tiers = ["On-Time", "Slightly Late (1-3d)", "Severely Late (>3d)"]
    t_df = sla_tier_df.set_index("sla_tier").reindex(order_tiers).reset_index()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.8))
    colors = ["#0f766e", "#d97706", "#b91c1c"]

    bars1 = ax1.bar(t_df["sla_tier"], t_df["one_star_rate_pct"], color=colors)
    ax1.set_title("1-Star Review Rate by Delivery SLA Tier", fontweight="bold")
    ax1.set_ylabel("1-Star Review Share (%)")
    ax1.tick_params(axis="x", rotation=15)
    for b in bars1:
        ax1.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.8, f"{b.get_height():.1f}%", ha="center", fontweight="bold")

    bars2 = ax2.bar(t_df["sla_tier"], t_df["repeat_buyer_rate_pct"], color=colors)
    ax2.set_title("Buyer Repeat-Order Rate by First-Order SLA", fontweight="bold")
    ax2.set_ylabel("Repeat Buyer Rate (%)")
    ax2.tick_params(axis="x", rotation=15)
    for b in bars2:
        ax2.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.08, f"{b.get_height():.2f}%", ha="center", fontweight="bold")

    plt.tight_layout()
    p2 = figures_dir / "02_sla_tier_reviews_and_repeat.png"
    fig.savefig(p2, dpi=160)
    plt.close(fig)
    saved.append(p2.name)

    # 3. Buyer Cohort Retention Heatmap (Months 1..6)
    offset_cols = [c for c in [1, 2, 3, 4, 5, 6] if c in cohort_matrix.columns]
    if offset_cols and len(cohort_matrix) > 0:
        heat_data = cohort_matrix[offset_cols].head(14)
        fig, ax = plt.subplots(figsize=(10, 6.2))
        im = ax.imshow(heat_data.fillna(0).values, cmap="YlGnBu", aspect="auto")
        ax.set_xticks(range(len(offset_cols)))
        ax.set_xticklabels([f"M+{c}" for c in offset_cols])
        ax.set_yticks(range(len(heat_data)))
        ax.set_yticklabels([f"{idx} (n={int(cohort_matrix.loc[idx, 'cohort_buyers'])})" for idx in heat_data.index])
        ax.set_title("Monthly Buyer Cohort Repeat Rate (% of Acquisition Cohort, M+1 to M+6)", fontweight="bold", pad=10)
        for i in range(len(heat_data)):
            for j in range(len(offset_cols)):
                val = heat_data.iloc[i, j]
                if pd.notna(val) and val > 0:
                    ax.text(j, i, f"{val:.2f}%", ha="center", va="center", color="#0f172a", fontsize=8)
        fig.colorbar(im, ax=ax, label="Repeat Rate (%)")
        plt.tight_layout()
        p3 = figures_dir / "03_cohort_retention_heatmap.png"
        fig.savefig(p3, dpi=160)
        plt.close(fig)
        saved.append(p3.name)

    # 4. Fulfillment Skewness & Top 10 Categories by GMV at Risk
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))
    clipped_days = sla_df["total_fulfillment_days"].dropna().clip(upper=45)
    ax1.hist(clipped_days, bins=36, color="#1d4ed8", alpha=0.8, edgecolor="white")
    ax1.axvline(sla_df["total_fulfillment_days"].median(), color="#0f766e", linestyle="--", linewidth=2, label=f"Median: {sla_df['total_fulfillment_days'].median():.1f}d")
    ax1.axvline(sla_df["total_fulfillment_days"].quantile(0.90), color="#dc2626", linestyle="--", linewidth=2, label=f"P90: {sla_df['total_fulfillment_days'].quantile(0.90):.1f}d")
    ax1.set_title("Right-Skewed Fulfillment Duration (Clipped at 45d)", fontweight="bold")
    ax1.set_xlabel("Days from Purchase to Delivery")
    ax1.set_ylabel("Delivered Orders")
    ax1.legend()

    top_cats = category_df.head(10).iloc[::-1]
    ax2.barh(top_cats["category_english"], top_cats["gmv_at_risk_late_low_review"] / 1000.0, color="#b91c1c", alpha=0.88)
    ax2.set_title("Top 10 Categories by GMV at Risk (Late + <=2★)", fontweight="bold")
    ax2.set_xlabel("Payment GMV at Risk (R$ Thousands)")
    plt.tight_layout()
    p4 = figures_dir / "04_fulfillment_skew_and_category_risk.png"
    fig.savefig(p4, dpi=160)
    plt.close(fig)
    saved.append(p4.name)

    return saved


def build_excel_workbook(
    excel_path: Path,
    summary_kpis: dict,
    category_df: pd.DataFrame,
    seller_df: pd.DataFrame,
    sla_tier_df: pd.DataFrame,
    cohort_matrix: pd.DataFrame,
    route_iqr_df: pd.DataFrame,
) -> None:
    """Create executive workbook with VLOOKUP + _xlfn.XLOOKUP formulas and Pivot-style sheets."""
    excel_path.parent.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()

    header_fill = PatternFill("solid", fgColor="0F172A")
    header_font = Font(color="FFFFFF", bold=True)
    accent_fill = PatternFill("solid", fgColor="E2E8F0")

    def write_df_sheet(ws, df: pd.DataFrame, start_row: int = 1) -> None:
        for c_idx, col in enumerate(df.columns, start=1):
            cell = ws.cell(row=start_row, column=c_idx, value=str(col))
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        for r_idx, row in enumerate(df.itertuples(index=False), start=start_row + 1):
            for c_idx, val in enumerate(row, start=1):
                clean_val = None if pd.isna(val) else val
                ws.cell(row=r_idx, column=c_idx, value=clean_val)
        for c_idx in range(1, len(df.columns) + 1):
            col_letter = get_column_letter(c_idx)
            max_len = max(
                [len(str(ws.cell(row=r, column=c_idx).value or "")) for r in range(start_row, start_row + len(df) + 1)]
                + [12]
            )
            ws.column_dimensions[col_letter].width = min(max_len + 4, 34)

    # Sheet 1: Executive Summary
    ws_exec = wb.active
    ws_exec.title = "Executive_Summary"
    ws_exec["A1"] = "Olist Marketplace Revenue Leakage & SLA Executive Model"
    ws_exec["A1"].font = Font(size=14, bold=True, color="0F172A")
    ws_exec["A3"] = "KPI Metric"
    ws_exec["B3"] = "Observed Value"
    ws_exec["C3"] = "Source / Formula Notes"
    for col in ("A3", "B3", "C3"):
        ws_exec[col].fill = header_fill
        ws_exec[col].font = header_font

    kpi_rows = [
        ("Delivered Orders Analyzed", summary_kpis["delivered_orders"], "SQLite v_order_sla_decomp"),
        ("On-Time Delivery Rate (%)", summary_kpis["otdr_pct"], "Delivered <= Estimated Date"),
        ("Severely Late >3d Rate (%)", summary_kpis["severe_late_pct"], "Delivered > Estimated + 3 days"),
        ("Seller Dispatch Breach Rate (%)", summary_kpis["seller_dispatch_breach_pct"], "Delivered to carrier > shipping_limit_date"),
        ("Total Delivered GMV (R$)", "=SUM(Category_Leakage!C2:C100)", "Excel SUM across Category_Leakage"),
        ("Total GMV at Risk (Late + <=2★, R$)", "=SUM(Category_Leakage!H2:H100)", "Excel SUM across Category_Leakage"),
        ("On-Time First-Order Repeat Rate (%)", summary_kpis["ontime_repeat_pct"], "customer_unique_id cohorts"),
        ("Severely Late (>3d) Repeat Rate (%)", summary_kpis["severe_late_repeat_pct"], "customer_unique_id cohorts"),
        ("1-Star Rate (On-Time vs Severe Late)", f"{summary_kpis['ontime_one_star_pct']}% vs {summary_kpis['severe_late_one_star_pct']}%", "Review collapse under >3d delay"),
    ]
    for idx, (label, val, note) in enumerate(kpi_rows, start=4):
        ws_exec.cell(row=idx, column=1, value=label).fill = accent_fill
        ws_exec.cell(row=idx, column=2, value=val)
        ws_exec.cell(row=idx, column=3, value=note)
    ws_exec.column_dimensions["A"].width = 38
    ws_exec.column_dimensions["B"].width = 22
    ws_exec.column_dimensions["C"].width = 42

    # Sheet 2: Category Leakage
    ws_cat = wb.create_sheet("Category_Leakage")
    write_df_sheet(ws_cat, category_df.head(80))

    # Sheet 3: Risk Tier Thresholds (for VLOOKUP & XLOOKUP)
    ws_thresh = wb.create_sheet("Risk_Tier_Thresholds")
    thresh_df = pd.DataFrame({
        "gmv_quartile": [1, 2, 3, 4],
        "seller_tier_label": ["Q1 Strategic High-GMV", "Q2 Core Growth", "Q3 Mid-Tail", "Q4 Long-Tail"],
        "sla_review_action": ["Executive Account Review", "Automated SLA Alert", "Self-Serve Portal Notice", "Standard Monitoring"],
    })
    write_df_sheet(ws_thresh, thresh_df)

    # Sheet 4: Seller Risk Scorecard (Top 250 Sellers with dynamic VLOOKUP & _xlfn.XLOOKUP)
    ws_seller = wb.create_sheet("Seller_Risk_Scorecard")
    top_sellers = seller_df.head(250).copy()
    write_df_sheet(ws_seller, top_sellers)
    tier_col = len(top_sellers.columns) + 1
    action_col = len(top_sellers.columns) + 2
    q_col_letter = get_column_letter(list(top_sellers.columns).index("gmv_quartile") + 1)

    ws_seller.cell(row=1, column=tier_col, value="seller_tier_vlookup").fill = header_fill
    ws_seller.cell(row=1, column=tier_col).font = header_font
    ws_seller.cell(row=1, column=action_col, value="action_xlookup").fill = header_fill
    ws_seller.cell(row=1, column=action_col).font = header_font

    for r in range(2, len(top_sellers) + 2):
        ws_seller.cell(
            row=r,
            column=tier_col,
            value=f"=VLOOKUP({q_col_letter}{r}, Risk_Tier_Thresholds!$A$2:$C$5, 2, FALSE)",
        )
        ws_seller.cell(
            row=r,
            column=action_col,
            value=f"=_xlfn.XLOOKUP({q_col_letter}{r}, Risk_Tier_Thresholds!$A$2:$A$5, Risk_Tier_Thresholds!$C$2:$C$5, \"Standard Monitoring\")",
        )
    ws_seller.column_dimensions[get_column_letter(tier_col)].width = 24
    ws_seller.column_dimensions[get_column_letter(action_col)].width = 26

    # Sheet 5: Cohort Retention & SLA Impact
    ws_cohort = wb.create_sheet("Cohort_Retention")
    write_df_sheet(ws_cohort, sla_tier_df, start_row=1)
    if len(cohort_matrix) > 0:
        cm_reset = cohort_matrix.reset_index()
        write_df_sheet(ws_cohort, cm_reset, start_row=len(sla_tier_df) + 4)

    # Sheet 6: Route IQR Outliers
    ws_iqr = wb.create_sheet("Route_IQR_Outliers")
    write_df_sheet(ws_iqr, route_iqr_df.head(60))

    wb.save(excel_path)


def run_full_analysis(project_root: Path) -> dict:
    """Execute SQL queries, compute cohort/IQR metrics, export charts, Excel, and JSON."""
    db_path = project_root / "data" / "olist.db"
    reports_dir = project_root / "reports"
    figures_dir = reports_dir / "figures"
    frontend_data_dir = project_root.parent / "client" / "data"
    reports_dir.mkdir(parents=True, exist_ok=True)
    frontend_data_dir.mkdir(parents=True, exist_ok=True)

    with sqlite3.connect(db_path) as conn:
        recon = verify_reconciliation(conn)
        status_df = pd.read_sql_query(
            "SELECT order_status, COUNT(*) AS order_count FROM orders GROUP BY order_status ORDER BY order_count DESC",
            conn,
        )
        sla_df = pd.read_sql_query("SELECT * FROM v_order_sla_decomp", conn)
        seller_df = pd.read_sql_query("SELECT * FROM v_seller_sla_summary", conn)
        monthly_df = pd.read_sql_query("SELECT * FROM v_monthly_sla_trends", conn)
        buyer_seq_df = pd.read_sql_query("SELECT * FROM v_buyer_order_sequences", conn)
        category_df = pd.read_sql_query("SELECT * FROM v_category_leakage_summary", conn)

    # Buyer cohort stats (unique buyers based on customer_unique_id)
    first_orders = buyer_seq_df[buyer_seq_df["order_seq"] == 1].copy()
    first_orders["is_repeat_buyer"] = (first_orders["lifetime_delivered_orders"] >= 2).astype(int)

    sla_tier_order_stats = (
        sla_df.groupby("sla_tier", as_index=False)
        .agg(
            delivered_orders=("order_id", "count"),
            avg_review_score=("avg_review_score", "mean"),
            one_star_rate_pct=("min_review_score", lambda s: 100.0 * (s == 1).mean()),
            total_payment_gmv=("total_payment_value", "sum"),
        )
    )
    sla_tier_repeat_stats = (
        first_orders.groupby("first_order_sla_tier", as_index=False)
        .agg(
            unique_buyers=("customer_unique_id", "count"),
            repeat_buyers=("is_repeat_buyer", "sum"),
            repeat_buyer_rate_pct=("is_repeat_buyer", lambda s: 100.0 * s.mean()),
        )
        .rename(columns={"first_order_sla_tier": "sla_tier"})
    )
    sla_tier_df = sla_tier_order_stats.merge(sla_tier_repeat_stats, on="sla_tier", how="left").round(3)

    cohort_matrix = build_monthly_cohort_matrix(buyer_seq_df, max_offset=6)

    # IQR & Skewness diagnostics
    skew_iqr_diagnostics = {
        "seller_dispatch_days": compute_iqr_bounds(sla_df["seller_dispatch_days"]),
        "carrier_transit_days": compute_iqr_bounds(sla_df["carrier_transit_days"]),
        "total_fulfillment_days": compute_iqr_bounds(sla_df["total_fulfillment_days"]),
        "sla_breach_days": compute_iqr_bounds(sla_df["sla_breach_days"]),
        "freight_to_price_ratio": compute_iqr_bounds(sla_df["freight_to_price_ratio"]),
    }

    # Route-level IQR anomaly audit (routes with >= 50 delivered orders)
    sla_df["route"] = sla_df["seller_state"].fillna("UNK") + " -> " + sla_df["customer_state"].fillna("UNK")
    route_groups = sla_df.groupby("route")
    route_rows = []
    for route_name, grp in route_groups:
        if len(grp) < 50:
            continue
        fr = grp["freight_to_price_ratio"].dropna()
        q1, q3 = fr.quantile(0.25), fr.quantile(0.75)
        fence = q3 + 1.5 * (q3 - q1)
        anomaly_pct = 100.0 * (fr > fence).mean() if len(fr) else 0.0
        route_rows.append({
            "route": route_name,
            "delivered_orders": int(len(grp)),
            "late_rate_pct": round(float(100.0 * grp["is_late"].mean()), 2),
            "median_fulfillment_days": round(float(grp["total_fulfillment_days"].median()), 2),
            "p90_fulfillment_days": round(float(grp["total_fulfillment_days"].quantile(0.90)), 2),
            "median_freight_ratio": round(float(fr.median()), 4),
            "iqr_upper_freight_fence": round(float(fence), 4),
            "freight_outlier_pct": round(float(anomaly_pct), 2),
            "total_gmv": round(float(grp["total_item_price"].sum()), 2),
        })
    route_iqr_df = pd.DataFrame(route_rows).sort_values(
        by=["late_rate_pct", "delivered_orders"], ascending=[False, False]
    )

    # Top KPI dictionary
    tier_lookup = sla_tier_df.set_index("sla_tier")
    overall_repeat_pct = round(float(100.0 * first_orders["is_repeat_buyer"].mean()), 2)
    summary_kpis = {
        "total_orders_all_statuses": int(status_df["order_count"].sum()),
        "delivered_orders": int(len(sla_df)),
        "unique_delivered_buyers": int(first_orders["customer_unique_id"].nunique()),
        "overall_repeat_buyer_pct": overall_repeat_pct,
        "otdr_pct": round(float(100.0 * (1.0 - sla_df["is_late"].mean())), 2),
        "late_rate_pct": round(float(100.0 * sla_df["is_late"].mean()), 2),
        "severe_late_pct": round(float(100.0 * sla_df["is_severe_late"].mean()), 2),
        "seller_dispatch_breach_pct": round(float(100.0 * sla_df["is_seller_dispatch_late"].mean()), 2),
        "total_delivered_gmv_brl": round(float(sla_df["total_item_price"].sum()), 2),
        "total_delivered_freight_brl": round(float(sla_df["total_freight_value"].sum()), 2),
        "gmv_at_risk_late_low_review_brl": round(float(category_df["gmv_at_risk_late_low_review"].sum()), 2),
        "ontime_one_star_pct": round(float(tier_lookup.loc["On-Time", "one_star_rate_pct"]), 2),
        "severe_late_one_star_pct": round(float(tier_lookup.loc["Severely Late (>3d)", "one_star_rate_pct"]), 2),
        "ontime_repeat_pct": round(float(tier_lookup.loc["On-Time", "repeat_buyer_rate_pct"]), 2),
        "severe_late_repeat_pct": round(float(tier_lookup.loc["Severely Late (>3d)", "repeat_buyer_rate_pct"]), 2),
    }

    chart_files = generate_charts(monthly_df, sla_tier_df, cohort_matrix, category_df, sla_df, figures_dir)
    build_excel_workbook(
        reports_dir / "marketplace_leakage_model.xlsx",
        summary_kpis,
        category_df,
        seller_df,
        sla_tier_df,
        cohort_matrix,
        route_iqr_df,
    )

    metrics_payload = {
        "reconciliation": recon,
        "order_status_funnel": status_df.to_dict(orient="records"),
        "kpis": summary_kpis,
        "sla_tier_impact": sla_tier_df.to_dict(orient="records"),
        "skewness_and_iqr": skew_iqr_diagnostics,
        "top_10_risk_categories": category_df.head(10).to_dict(orient="records"),
        "top_10_risk_routes": route_iqr_df.head(10).to_dict(orient="records"),
        "top_10_high_gmv_late_sellers": (
            seller_df[seller_df["delivered_orders"] >= 30]
            .sort_values(by=["late_rate_pct", "total_gmv"], ascending=[False, False])
            .head(10)
            .to_dict(orient="records")
        ),
        "monthly_trends": monthly_df[monthly_df["delivered_orders"] >= 100].to_dict(orient="records"),
        "charts": chart_files,
    }

    (reports_dir / "metrics_summary.json").write_text(
        json.dumps(metrics_payload, indent=2), encoding="utf-8"
    )
    json_text = json.dumps(metrics_payload, indent=2)
    (frontend_data_dir / "olist_summary.json").write_text(json_text, encoding="utf-8")
    (frontend_data_dir / "olist_summary.js").write_text(
        f"window.OLIST_SUMMARY = {json_text};\n", encoding="utf-8"
    )
    frontend_fig_dir = project_root.parent / "client" / "figures"
    frontend_fig_dir.mkdir(parents=True, exist_ok=True)
    for fig_name in chart_files:
        shutil.copy2(figures_dir / fig_name, frontend_fig_dir / fig_name)
    return metrics_payload


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    result = run_full_analysis(root)
    print("Reconciliation:", result["reconciliation"])
    print("KPIs:", json.dumps(result["kpis"], indent=2))

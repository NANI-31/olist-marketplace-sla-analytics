# Flagship 1 — Olist Marketplace Revenue Leakage, Seller SLA & Cohort Intelligence

> **Live Static Showcase & 5-Flagship Portfolio Hub:** `client/index.html` (ready for GitHub Pages deployment or direct browser preview)  
> **Dataset Source:** [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) (99,441 real marketplace orders across 9 relational tables)

---

## 1. Business Problem

Three-sided e-commerce marketplaces lose customer trust and repeat lifetime value when delivery promises fail or shipping costs dwarf item prices. Operations leaders need an auditable SQL warehouse that:

1. **Separates Seller Dispatch Lag from Carrier Transit Lag** instead of blaming carriers indiscriminately.
2. **Eliminates Olist Schema Traps** (`customer_id` regenerating on every order; multi-item × multi-payment join inflation).
3. **Quantifies Review Collapse & Repeat-Buyer Retention** across first-order SLA outcomes (`On-Time`, `Slightly Late 1–3d`, `Severely Late >3d`).
4. **Flags Route-Level Freight & Latency Outliers** using IQR upper fences (`Q3 + 1.5 × IQR`) rather than misleading averages on heavily right-skewed distributions.

---

## 2. Verified Key Findings (`99,441` Total Orders / `96,455` Delivered Orders)

| Metric | Observed Result | Business Implication |
| :--- | :--- | :--- |
| **SQL Reconciliation (`orders` / `items` / `payments`)** | `99,441 == 99,441` orders · `R$ 13,591,643.70` GMV · `R$ 16,008,872.12` payments | **Zero join inflation** verified automatically by `src/verify_system.py`. |
| **On-Time Delivery Rate (OTDR)** | **91.89%** (`8.11%` late; `5.35%` severely late `>3d`) | Over half of late deliveries miss the promise by more than 3 days. |
| **Seller Dispatch Breach Rate** | **9.02%** handed to carrier *after* `shipping_limit_date` | Seller-side fulfillment delays are a larger breach trigger than pure carrier lateness. |
| **1-Star Review Collapse** | **6.59%** (On-Time) → **13.71%** (1–3d Late) → **61.55%** (`>3d` Late) | Crossing the 3-day late threshold causes nearly a **10× jump in 1-star reviews**. |
| **Buyer Repeat Rate (`customer_unique_id`)** | **3.04%** (On-Time 1st order) vs. **2.57%** (`>3d` Late 1st order) | Severe initial delivery failure cuts already-scarce repeat buying by ~15% relative. |
| **GMV at Risk (Late + `<=2★` Review)** | **R$ 746,390.77** across delivered orders | Concentrated in `watches_gifts`, `health_beauty`, and `bed_bath_table`. |
| **Fulfillment Skewness & Freight Outliers** | Fulfillment skewness `3.834` (Median `10.22d` vs. P90 `23.10d`); Freight ratio skewness `9.671` (`6.62%` above IQR fence `0.754`) | Median/P90/IQR metrics are mandatory; raw averages severely understate tail delays. |

### Top Risk Routes (`>= 50` Delivered Orders)

| Route (`Seller → Buyer`) | Delivered Orders | Late Rate | Median / P90 Fulfillment | Freight Outlier Share |
| :--- | :---: | :---: | :---: | :---: |
| `SP → AL` | 256 | **26.17%** | 22.96d / 41.01d | 8.98% |
| `MA → SP` | 124 | **25.00%** | 13.39d / 26.52d | 4.03% |
| `RJ → CE` | 54 | **22.22%** | 20.33d / 37.26d | 5.56% |
| `SP → MA` | 492 | **21.34%** | 19.59d / 35.01d | 5.89% |
| `SP → PI` | 329 | **18.24%** | 16.77d / 32.21d | 7.60% |

---

## 3. Architecture & Repository Layout

```rust
02_olist_marketplace_sla_analytics/
├── client/                              # Self-contained web dashboard + 5-Flagship Portfolio Hub
│   ├── index.html
│   ├── data/olist_summary.json & .js
│   └── figures/*.png
├── server/                              # Python analytics, SQLite warehouse, notebooks & reports
│   ├── data/
│   │   ├── raw/                         # Gitignored full 9 Olist CSVs (~126 MB)
│   │   ├── sample/                      # Committed 500-order fixture for verification
│   │   └── olist.db                     # Normalized, indexed SQLite warehouse (gitignored)
│   ├── docs/
│   │   └── metric_spec.md
│   ├── sql/
│   │   ├── 01_order_sla_decomp.sql      # CTE-safe fact view, materialized mart & SLA lag view
│   │   └── 02_seller_cohort_views.sql   # Window functions (LAG, DENSE_RANK, NTILE, FIRST_VALUE)
│   ├── src/
│   │   ├── download_data.py             # Downloads all 9 Olist CSVs
│   │   ├── ingest_sqlite.py             # Builds normalized 9-table SQLite DB + indexes
│   │   ├── sql_views.py                 # Applies SQL analytical views
│   │   ├── create_sample_fixture.py     # Extracts deterministic 500-order verification fixture
│   │   ├── analyze_marketplace.py       # Cohort retention, IQR/skewness, Matplotlib, Excel, JSON
│   │   └── verify_system.py             # Standalone SQL, reconciliation & IQR verification
│   ├── notebooks/
│   │   └── 01_olist_audit.ipynb         # Executed end-to-end via nbclient
│   ├── reports/
│   │   ├── marketplace_leakage_model.xlsx # 6-tab Executive Workbook (VLOOKUP + _xlfn.XLOOKUP)
│   │   ├── metrics_summary.json         # Exact audited KPI & diagnostic outputs
│   │   └── figures/                     # 4 high-resolution analytical charts
│   └── requirements.txt
├── .gitignore
└── README.md
```

---

## 4. Quickstart & Verification

```rust
# 1. Install server dependencies
cd server
pip install -r requirements.txt

# 2. Download dataset, build SQLite warehouse, apply SQL views, and run full analysis
python -m src.download_data
python -m src.ingest_sqlite
python -m src.sql_views
python -m src.analyze_marketplace

# 3. Run standalone SQL & data-integrity verification (uses committed data/sample/)
python -m src.verify_system

# 4. Preview the interactive web showcase locally (from project root)
# Open client/index.html directly in your browser (or serve via python -m http.server -d client 8000)
```

---

## 5. Known Limitations & Next Integration

- **Observational Retention Correlation:** First-order late delivery strongly coincides with 1-star review spikes (`6.59%` → `61.55%`) and lower repeat purchase rates (`3.04%` → `2.57%`), though long-distance northern routes also correlate with buyer demographics.
- **Downstream Synergy (Flagship 5 — `SQLPilot`):** The normalized `olist.db` warehouse built here serves directly as a real enterprise database inside Flagship 5's stateful LangGraph Text-to-SQL copilot.

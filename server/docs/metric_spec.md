# Metric Dictionary & Analytical Problem Specification — Flagship 1

## 1. Business Problem

Three-sided e-commerce marketplaces lose repeat customers and absorb support/refund costs when delivery SLAs fail or shipping freight becomes disproportionate to item price. Leadership needs an auditable SQL warehouse separating **seller dispatch lag** from **carrier transit lag**, quantifying **first-order SLA impact on buyer cohort retention**, and flagging **route-level freight/delay outliers**.

## 2. Known Olist Schema Traps & Mitigations

| Schema Trap | Naive Mistake | Production Mitigation Implemented |
| :--- | :--- | :--- |
| **`customer_id` vs. `customer_unique_id`** | Grouping cohorts by `customer_id` yields 0% repeat buyers because `customer_id` regenerates per order. | Join `orders` -> `customers` and group all retention cohorts strictly on `customer_unique_id`. |
| **Multi-item × multi-payment join inflation** | Joining `order_items` directly to `order_payments` on `order_id` duplicates `payment_value` and `price`. | Aggregate `order_items` and `order_payments` in separate `order_id`-keyed CTEs before joining. |
| **Geolocation duplicate zip prefixes** | Joining `olist_geolocation_dataset.csv` (~1M rows) directly multiplies rows per zip prefix. | Deduplicate to `dim_geolocation` keyed on `geolocation_zip_code_prefix` (`AVG(lat/lng)`). |
| **Canceled/non-delivered orders** | Computing delivery delay across all statuses mixes missing timestamps with transit delays. | Separate lifecycle funnel counts from delivered-order SLA metrics (`order_status = 'delivered'`). |

## 3. Core Metrics & Formulas

- **Seller Dispatch Lag (Days):** `(order_delivered_carrier_date - order_approved_at)` in days.
- **Carrier Transit Lag (Days):** `(order_delivered_customer_date - order_delivered_carrier_date)` in days.
- **Total Fulfillment Days:** `(order_delivered_customer_date - order_purchase_timestamp)` in days.
- **SLA Breach Days:** `(order_delivered_customer_date - order_estimated_delivery_date)` in days (`> 0` = Late Delivery).
- **On-Time Delivery Rate (OTDR):** Share of delivered orders with `order_delivered_customer_date <= order_estimated_delivery_date`.
- **Freight-to-Price Ratio:** `total_freight_value / total_item_price` for orders with `total_item_price > 0`.
- **IQR Anomaly Fence (Route-Adjusted):** Values exceeding `Q3 + 1.5 × (Q3 - Q1)` for delivery delay or freight ratio.
- **Buyer Cohort Repeat Rate:** Share of `customer_unique_id` buyers in acquisition month `M` placing `>= 2` orders, stratified by whether their **first delivered order** was On-Time vs. Late (`> 3` days).

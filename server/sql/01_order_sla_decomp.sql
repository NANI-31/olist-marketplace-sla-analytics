-- Flagship 1: Order-Level SLA Decomposition & Join-Inflation-Safe Fact View
-- Aggregates order_items, order_payments, and order_reviews in separate CTEs
-- keyed by order_id before joining to orders/customers/sellers/products.

DROP VIEW IF EXISTS v_order_fact_clean;
DROP VIEW IF EXISTS v_order_sla_decomp;

CREATE VIEW v_order_fact_clean AS
WITH cte_items AS (
    SELECT
        oi.order_id,
        COUNT(*) AS item_count,
        COUNT(DISTINCT oi.seller_id) AS distinct_sellers,
        ROUND(SUM(oi.price), 2) AS total_item_price,
        ROUND(SUM(oi.freight_value), 2) AS total_freight_value,
        MIN(oi.seller_id) AS primary_seller_id,
        MIN(oi.product_id) AS primary_product_id,
        MAX(oi.shipping_limit_date) AS max_shipping_limit_date
    FROM order_items oi
    GROUP BY oi.order_id
),
cte_payments AS (
    SELECT
        op.order_id,
        COUNT(*) AS payment_count,
        ROUND(SUM(op.payment_value), 2) AS total_payment_value,
        MAX(op.payment_installments) AS max_installments,
        MIN(op.payment_type) AS primary_payment_type
    FROM order_payments op
    GROUP BY op.order_id
),
cte_reviews AS (
    SELECT
        r.order_id,
        COUNT(*) AS review_count,
        ROUND(AVG(r.review_score), 2) AS avg_review_score,
        MIN(r.review_score) AS min_review_score
    FROM order_reviews r
    GROUP BY r.order_id
)
SELECT
    o.order_id,
    o.customer_id,
    c.customer_unique_id,
    c.customer_city,
    c.customer_state,
    o.order_status,
    o.order_purchase_timestamp,
    strftime('%Y-%m', o.order_purchase_timestamp) AS purchase_month,
    o.order_approved_at,
    o.order_delivered_carrier_date,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    COALESCE(ci.item_count, 0) AS item_count,
    COALESCE(ci.distinct_sellers, 0) AS distinct_sellers,
    COALESCE(ci.total_item_price, 0.0) AS total_item_price,
    COALESCE(ci.total_freight_value, 0.0) AS total_freight_value,
    ci.primary_seller_id,
    s.seller_state,
    ci.primary_product_id,
    COALESCE(ct.product_category_name_english, p.product_category_name, 'uncategorized') AS category_english,
    ci.max_shipping_limit_date,
    COALESCE(cp.payment_count, 0) AS payment_count,
    COALESCE(cp.total_payment_value, 0.0) AS total_payment_value,
    COALESCE(cp.max_installments, 0) AS max_installments,
    cp.primary_payment_type,
    cr.avg_review_score,
    cr.min_review_score
FROM orders o
INNER JOIN customers c
    ON o.customer_id = c.customer_id
LEFT JOIN cte_items ci
    ON o.order_id = ci.order_id
LEFT JOIN sellers s
    ON ci.primary_seller_id = s.seller_id
LEFT JOIN products p
    ON ci.primary_product_id = p.product_id
LEFT JOIN category_translation ct
    ON p.product_category_name = ct.product_category_name
LEFT JOIN cte_payments cp
    ON o.order_id = cp.order_id
LEFT JOIN cte_reviews cr
    ON o.order_id = cr.order_id;


DROP TABLE IF EXISTS mart_order_fact;
CREATE TABLE mart_order_fact AS
SELECT * FROM v_order_fact_clean;

CREATE INDEX idx_mart_order_id ON mart_order_fact(order_id);
CREATE INDEX idx_mart_status ON mart_order_fact(order_status);
CREATE INDEX idx_mart_customer_unique ON mart_order_fact(customer_unique_id);
CREATE INDEX idx_mart_seller ON mart_order_fact(primary_seller_id);

CREATE VIEW v_order_sla_decomp AS
SELECT
    f.*,
    ROUND(julianday(f.order_delivered_carrier_date) - julianday(f.order_approved_at), 4) AS seller_dispatch_days,
    ROUND(julianday(f.order_delivered_customer_date) - julianday(f.order_delivered_carrier_date), 4) AS carrier_transit_days,
    ROUND(julianday(f.order_delivered_customer_date) - julianday(f.order_purchase_timestamp), 4) AS total_fulfillment_days,
    ROUND(julianday(f.order_delivered_customer_date) - julianday(f.order_estimated_delivery_date), 4) AS sla_breach_days,
    CASE
        WHEN julianday(f.order_delivered_customer_date) > julianday(f.order_estimated_delivery_date) THEN 1
        ELSE 0
    END AS is_late,
    CASE
        WHEN (julianday(f.order_delivered_customer_date) - julianday(f.order_estimated_delivery_date)) > 3.0 THEN 1
        ELSE 0
    END AS is_severe_late,
    CASE
        WHEN f.max_shipping_limit_date IS NOT NULL
         AND julianday(f.order_delivered_carrier_date) > julianday(f.max_shipping_limit_date) THEN 1
        ELSE 0
    END AS is_seller_dispatch_late,
    CASE
        WHEN f.total_item_price > 0 THEN ROUND(f.total_freight_value / f.total_item_price, 4)
        ELSE NULL
    END AS freight_to_price_ratio,
    CASE
        WHEN (julianday(f.order_delivered_customer_date) - julianday(f.order_estimated_delivery_date)) <= 0 THEN 'On-Time'
        WHEN (julianday(f.order_delivered_customer_date) - julianday(f.order_estimated_delivery_date)) <= 3.0 THEN 'Slightly Late (1-3d)'
        ELSE 'Severely Late (>3d)'
    END AS sla_tier
FROM mart_order_fact f
WHERE f.order_status = 'delivered'
  AND f.order_approved_at IS NOT NULL
  AND f.order_delivered_carrier_date IS NOT NULL
  AND f.order_delivered_customer_date IS NOT NULL
  AND f.order_estimated_delivery_date IS NOT NULL;

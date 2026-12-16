-- Flagship 1: Window-Function Views for Seller Risk, Monthly Trends, Cohorts & Category Leakage

DROP VIEW IF EXISTS v_seller_sla_summary;
DROP VIEW IF EXISTS v_monthly_sla_trends;
DROP VIEW IF EXISTS v_buyer_order_sequences;
DROP VIEW IF EXISTS v_category_leakage_summary;

CREATE VIEW v_seller_sla_summary AS
WITH seller_agg AS (
    SELECT
        primary_seller_id AS seller_id,
        seller_state,
        COUNT(*) AS delivered_orders,
        ROUND(SUM(total_item_price), 2) AS total_gmv,
        ROUND(SUM(total_freight_value), 2) AS total_freight,
        ROUND(AVG(seller_dispatch_days), 2) AS avg_dispatch_days,
        ROUND(AVG(carrier_transit_days), 2) AS avg_carrier_days,
        ROUND(100.0 * AVG(is_late), 2) AS late_rate_pct,
        ROUND(100.0 * AVG(is_seller_dispatch_late), 2) AS seller_dispatch_breach_pct,
        ROUND(AVG(avg_review_score), 2) AS avg_review_score,
        ROUND(100.0 * AVG(CASE WHEN min_review_score = 1 THEN 1.0 ELSE 0.0 END), 2) AS one_star_rate_pct
    FROM v_order_sla_decomp
    WHERE primary_seller_id IS NOT NULL
    GROUP BY primary_seller_id, seller_state
)
SELECT
    *,
    NTILE(4) OVER (ORDER BY total_gmv DESC) AS gmv_quartile,
    DENSE_RANK() OVER (ORDER BY late_rate_pct DESC, total_gmv DESC) AS sla_risk_rank
FROM seller_agg;


CREATE VIEW v_monthly_sla_trends AS
WITH monthly AS (
    SELECT
        purchase_month,
        COUNT(*) AS delivered_orders,
        ROUND(SUM(total_item_price), 2) AS total_gmv,
        ROUND(SUM(total_freight_value), 2) AS total_freight,
        ROUND(100.0 * (1.0 - AVG(is_late)), 2) AS otdr_pct,
        ROUND(100.0 * AVG(is_severe_late), 2) AS severe_late_pct,
        ROUND(100.0 * AVG(is_seller_dispatch_late), 2) AS seller_breach_pct,
        ROUND(AVG(avg_review_score), 2) AS avg_review_score
    FROM v_order_sla_decomp
    GROUP BY purchase_month
)
SELECT
    *,
    ROUND(LAG(otdr_pct) OVER (ORDER BY purchase_month), 2) AS prev_month_otdr_pct,
    ROUND(
        AVG(otdr_pct) OVER (
            ORDER BY purchase_month
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        ),
        2
    ) AS rolling_3m_otdr_pct
FROM monthly
ORDER BY purchase_month;


CREATE VIEW v_buyer_order_sequences AS
WITH delivered_buyers AS (
    SELECT
        order_id,
        customer_unique_id,
        customer_state,
        purchase_month,
        order_purchase_timestamp,
        total_item_price,
        total_payment_value,
        sla_breach_days,
        is_late,
        is_severe_late,
        sla_tier,
        avg_review_score
    FROM v_order_sla_decomp
)
SELECT
    *,
    ROW_NUMBER() OVER (
        PARTITION BY customer_unique_id
        ORDER BY order_purchase_timestamp, order_id
    ) AS order_seq,
    COUNT(*) OVER (PARTITION BY customer_unique_id) AS lifetime_delivered_orders,
    FIRST_VALUE(purchase_month) OVER (
        PARTITION BY customer_unique_id
        ORDER BY order_purchase_timestamp, order_id
    ) AS acquisition_month,
    FIRST_VALUE(sla_tier) OVER (
        PARTITION BY customer_unique_id
        ORDER BY order_purchase_timestamp, order_id
    ) AS first_order_sla_tier
FROM delivered_buyers;


CREATE VIEW v_category_leakage_summary AS
SELECT
    category_english,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(total_item_price), 2) AS total_gmv,
    ROUND(SUM(total_freight_value), 2) AS total_freight,
    ROUND(AVG(freight_to_price_ratio), 4) AS avg_freight_ratio,
    ROUND(100.0 * AVG(is_late), 2) AS late_rate_pct,
    ROUND(100.0 * AVG(CASE WHEN min_review_score = 1 THEN 1.0 ELSE 0.0 END), 2) AS one_star_rate_pct,
    ROUND(
        SUM(CASE WHEN is_late = 1 AND min_review_score <= 2 THEN total_payment_value ELSE 0.0 END),
        2
    ) AS gmv_at_risk_late_low_review
FROM v_order_sla_decomp
GROUP BY category_english
ORDER BY gmv_at_risk_late_low_review DESC;

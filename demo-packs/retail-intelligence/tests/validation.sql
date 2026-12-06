-- Validation queries for a loaded retail-intelligence pack; every check row should show ok = true.
-- Expects the full quickstart order: load, marts, rules, cockpit.
SET search_path TO retail, retail_cockpit;

SELECT table_name, row_count FROM (
    SELECT 1 AS ord, 'order_lines' AS table_name, count(*) AS row_count FROM order_lines
    UNION ALL SELECT 2, 'products', count(*) FROM products
    UNION ALL SELECT 3, 'customers', count(*) FROM customers
    UNION ALL SELECT 4, 'countries', count(*) FROM countries
    UNION ALL SELECT 5, 'orders (sale invoices)', count(*) FROM orders
    UNION ALL SELECT 6, 'return_lines', count(*) FROM return_lines
    UNION ALL SELECT 7, 'stock_levels', count(*) FROM stock_levels
    UNION ALL SELECT 8, 'replenishment_orders', count(*) FROM replenishment_orders
    UNION ALL SELECT 9, 'campaigns', count(*) FROM campaigns
    UNION ALL SELECT 10, 'refund_requests', count(*) FROM refund_requests
    UNION ALL SELECT 11, 'refund_decisions', count(*) FROM refund_decisions
    UNION ALL SELECT 12, 'rule_hits', count(*) FROM rule_hits
    UNION ALL SELECT 13, 'alerts', count(*) FROM alerts
    UNION ALL SELECT 14, 'alerts open', count(*) FROM alerts WHERE status = 'open'
    UNION ALL SELECT 15, 'refund_requests requested', count(*) FROM refund_requests WHERE status = 'requested'
) counts ORDER BY ord;

SELECT 'order revenue equals the goods lines' AS check_name,
       abs((SELECT sum(revenue) FROM orders) - (SELECT sum(quantity * unit_price) FROM order_lines
            WHERE invoice_kind = 'sale' AND line_kind = 'product' AND quantity > 0 AND unit_price > 0)) < 1 AS ok
UNION ALL
SELECT 'category revenue adds up to order revenue',
       abs((SELECT sum(revenue) FROM order_categories) - (SELECT sum(revenue) FROM orders)) < 1
UNION ALL
SELECT 'every customer with an order has an RFM segment',
       (SELECT count(DISTINCT customer_id) FROM orders WHERE customer_id IS NOT NULL) = (SELECT count(*) FROM customer_rfm)
UNION ALL
SELECT 'one refund request per cancellation invoice with a customer and a positive amount',
       (SELECT count(*) FROM refund_requests) = (SELECT count(*) FROM (
            SELECT invoice_no FROM order_lines WHERE invoice_kind = 'cancellation' AND customer_id IS NOT NULL
            GROUP BY invoice_no HAVING round(-sum(quantity * unit_price), 2) > 0) c)
UNION ALL
SELECT 'no recorded decision on a request that is still open', NOT EXISTS (
    SELECT 1 FROM refund_decisions d JOIN refund_requests r USING (refund_id) WHERE r.status = 'requested')
UNION ALL
SELECT 'stock never negative', NOT EXISTS (SELECT 1 FROM stock_levels WHERE closing_units < 0 OR opening_units < 0)
UNION ALL
SELECT 'every rule hit belongs to an alert', NOT EXISTS (
    SELECT 1 FROM rule_hits h LEFT JOIN alerts a USING (alert_id) WHERE a.alert_id IS NULL)
UNION ALL
SELECT 'open alerts were hit at "now"', NOT EXISTS (
    SELECT 1 FROM alerts a WHERE a.status = 'open' AND a.last_seen <> (SELECT as_of FROM clock))
UNION ALL
SELECT 'country codes are two letters or empty', NOT EXISTS (
    SELECT 1 FROM countries WHERE iso2 IS NOT NULL AND iso2 !~ '^[A-Z]{2}$');

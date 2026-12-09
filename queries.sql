-- Queries for Task 1 (PostgreSQL 16). Tables: see db/schema.sql.

-- (a) Which PENDING transfers have waited more than 1 hour, and who is involved?
-- Inner joins are safe: the foreign keys guarantee every transfer has a customer and recipient.
-- Oldest first, so the transfer that has waited longest is at the top.
SELECT
    t.id         AS transfer_id,
    c.name       AS customer_name,
    r.name       AS recipient_name,
    t.amount     AS amount,
    t.fee        AS fee,
    t.total      AS total,
    t.created_at AS created_at
FROM transfers t
JOIN customers  c ON c.id = t.customer_id
JOIN recipients r ON r.id = t.recipient_id
WHERE t.status = 'PENDING'
  AND t.created_at < now() - interval '1 hour'
ORDER BY t.created_at ASC;


-- (b) How much did each customer send, and pay in fees, this month? Highest first.
-- Half-open range (>= start of month, < start of next month): no gaps or double counting,
-- and the plain created_at column lets Postgres use the index.
-- Only PENDING and PAID count, because FAILED and CANCELLED moved no money.
-- Customers with no qualifying transfer this month do not appear (use query (c) for that idea).
SELECT
    c.id           AS customer_id,
    c.name         AS customer_name,
    SUM(t.amount)  AS total_amount,
    SUM(t.fee)     AS total_fees
FROM transfers t
JOIN customers c ON c.id = t.customer_id
WHERE t.status IN ('PENDING', 'PAID')
  AND t.created_at >= date_trunc('month', now())
  AND t.created_at <  date_trunc('month', now()) + interval '1 month'
GROUP BY c.id, c.name
ORDER BY total_amount DESC, c.id ASC;


-- (c) Which customers have never sent a transfer?
-- NOT EXISTS, not NOT IN: if the subquery ever returned a NULL, NOT IN would match nothing
-- and silently hide every customer. NOT EXISTS has no such trap and uses the customer_id index.
SELECT
    c.id         AS customer_id,
    c.name       AS customer_name,
    c.created_at AS created_at
FROM customers c
WHERE NOT EXISTS (
    SELECT 1
    FROM transfers t
    WHERE t.customer_id = c.id
)
ORDER BY c.id ASC;

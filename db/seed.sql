-- Sample data (fake names only). Run once on an EMPTY database, right after schema.sql.
-- Ids are auto-generated, so on a fresh database they follow insert order (1, 2, 3...).
-- Counts match the brief's minimum: 3 customers, 4 recipients, 10 transfers.

-- customers: ids 1-3
INSERT INTO customers (name) VALUES
    ('Tendai Sample'),   -- id 1
    ('Rudo Example'),    -- id 2
    ('Farai Demo');      -- id 3 (never sends a transfer: used by query c)

-- recipients: ids 1-4 (customer_id is the owner)
INSERT INTO recipients (customer_id, name) VALUES
    (1, 'Grace Payee'),      -- id 1, owned by customer 1
    (1, 'Blessing Payee'),   -- id 2, owned by customer 1
    (2, 'Tafara Payee'),     -- id 3, owned by customer 2
    (3, 'Chipo Payee');      -- id 4, owned by customer 3

-- transfers: ids 1-10
-- fee = 3% of amount, minimum 2.00, rounded to cents (half up). total = amount + fee.
-- Columns: customer_id, recipient_id, amount, fee, total, status, created_at
INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status, created_at) VALUES
    -- id 1: 10.00 x 3% = 0.30 -> below minimum -> fee 2.00, total 12.00
    (1, 1,   10.00,  2.00,   12.00, 'PENDING',   now() - interval '3 hours'),
    -- id 2: 66.67 x 3% = 2.0001 -> rounds to 2.00, total 68.67
    (1, 2,   66.67,  2.00,   68.67, 'PAID',      now() - interval '5 hours'),
    -- id 3: 100.00 x 3% = 3.00, total 103.00 (PENDING but only 30 min old: not older than 1 hour)
    (1, 1,  100.00,  3.00,  103.00, 'PENDING',   now() - interval '30 minutes'),
    -- id 4: 250.50 x 3% = 7.515 -> half up 7.52, total 258.02
    (1, 2,  250.50,  7.52,  258.02, 'FAILED',    now() - interval '8 hours'),
    -- id 5: 1000.00 x 3% = 30.00, total 1030.00 (last month)
    (1, 1, 1000.00, 30.00, 1030.00, 'PAID',      date_trunc('month', now()) - interval '3 days'),
    -- id 6: 75.00 x 3% = 2.25, total 77.25 (PENDING, 26 hours old)
    (2, 3,   75.00,  2.25,   77.25, 'PENDING',   now() - interval '26 hours'),
    -- id 7: 33.33 x 3% = 0.9999 -> below minimum -> fee 2.00, total 35.33
    (2, 3,   33.33,  2.00,   35.33, 'CANCELLED', now() - interval '4 hours'),
    -- id 8: 500.00 x 3% = 15.00, total 515.00
    (2, 3,  500.00, 15.00,  515.00, 'PAID',      now() - interval '10 hours'),
    -- id 9: 150.25 x 3% = 4.5075 -> rounds to 4.51, total 154.76 (last month)
    (2, 3,  150.25,  4.51,  154.76, 'PAID',      date_trunc('month', now()) - interval '10 days'),
    -- id 10: 999.99 x 3% = 29.9997 -> rounds to 30.00, total 1029.99 (PENDING, last month)
    (2, 3,  999.99, 30.00, 1029.99, 'PENDING',   date_trunc('month', now()) - interval '1 day');

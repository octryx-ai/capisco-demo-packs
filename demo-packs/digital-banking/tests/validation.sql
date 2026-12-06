-- Row counts and integrity checks of the digital-banking history (make validate).
SELECT 'customers' AS what, count(*) AS n FROM banking.customers
UNION ALL SELECT 'accounts', count(*) FROM banking.accounts
UNION ALL SELECT 'cards', count(*) FROM banking.cards
UNION ALL SELECT 'beneficiaries', count(*) FROM banking.beneficiaries
UNION ALL SELECT 'standing_orders', count(*) FROM banking.standing_orders
UNION ALL SELECT 'transactions', count(*) FROM banking.transactions
UNION ALL SELECT 'payments', count(*) FROM banking.payments
UNION ALL SELECT 'card_events', count(*) FROM banking.card_events
UNION ALL SELECT 'service_calls', count(*) FROM banking.service_calls;

SELECT status, count(*) AS payments, count(*) FILTER (WHERE review_required) AS reviewed,
       count(*) FILTER (WHERE attempts > 1) AS retried
FROM banking.payments GROUP BY status ORDER BY status;

SELECT service, outcome, count(*) AS calls FROM banking.service_calls GROUP BY 1, 2 ORDER BY 1, 2;

-- Each must be 0.
SELECT 'balance differs from opening + bookings' AS check, count(*) AS problems FROM banking.accounts a
WHERE a.balance_end <> a.opening_balance + coalesce((SELECT sum(amount) FROM banking.transactions t
                                                     WHERE t.account_id = a.account_id), 0)
UNION ALL SELECT 'executed payment without booking', count(*) FROM banking.payments p
WHERE p.status = 'executed' AND NOT EXISTS (SELECT 1 FROM banking.transactions t WHERE t.payment_id = p.payment_id
                                            AND t.account_id = p.account_id)
UNION ALL SELECT 'reviewed payment executed without approval', count(*) FROM banking.payments
WHERE review_required AND status = 'executed' AND review_decision IS DISTINCT FROM 'approved'
UNION ALL SELECT 'card frozen at the end without a freeze event', count(*) FROM banking.cards k
WHERE k.status_end = 'frozen' AND NOT EXISTS (SELECT 1 FROM banking.card_events e WHERE e.card_id = k.card_id)
UNION ALL SELECT 'IBAN not of the fictional country ZZ', count(*) FROM banking.accounts WHERE iban NOT LIKE 'ZZ%';

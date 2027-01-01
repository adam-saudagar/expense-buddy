-- Analytics contract fixture.
-- Expected figures are hand-computed:
--   budget_allowance = 500.0 (2026-11), total_spent = 100 + 50 + 25.5 = 175.5,
--   budget_left = 324.5, 15 days elapsed / 15 days left in November, pace 11.7 vs 21.63.
PRAGMA foreign_keys = ON;

INSERT INTO currencies (code, rate_to_eur) VALUES ('EUR', 1.0);

INSERT INTO accounts (id, name, currency, kind, description, viewer)
VALUES (1, 'Bank Alpha', 'EUR', 'current', 'everyday', 'alice');

INSERT INTO categories (id, kind, name) VALUES
    (1, 'expense', 'Utilities'),
    (2, 'expense', 'Groceries'),
    (3, 'expense', 'Restaurants'),
    (4, 'income', 'Salary'),
    (5, 'transfer', 'Initial');

INSERT INTO transactions
    (id, date, description, kind, category_id, from_account_id, to_account_id, amount, target_amount)
VALUES
    (1, '2026-10-20', 'Opening Balance', 'transfer', 5, NULL, 1, 1000.0, NULL),
    (2, '2026-10-20', 'October rent', 'expense', 1, 1, NULL, 999.0, NULL),
    (3, '2026-11-02', 'Groceries', 'expense', 2, 1, NULL, 100.0, NULL),
    (4, '2026-11-05', 'Lunch', 'expense', 3, 1, NULL, 50.0, NULL),
    (5, '2026-11-10', 'Salary', 'income', 4, NULL, 1, 200.0, NULL),
    (6, '2026-11-14', 'Coffee', 'expense', 2, 1, NULL, 25.5, NULL);

INSERT INTO budgets (month, allowance) VALUES
    ('2026-10', 5000.0),
    ('2026-11', 500.0);

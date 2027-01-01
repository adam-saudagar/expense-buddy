-- Running-balance colour fixture: four account kinds, Friend Loan ends at 40.0.
PRAGMA foreign_keys = ON;

INSERT INTO currencies (code, rate_to_eur) VALUES ('EUR', 1.0);

INSERT INTO accounts (id, name, currency, kind, description, viewer) VALUES
    (1, 'Cash Wallet', 'EUR', 'current', 'everyday cash', 'alice'),
    (2, 'Savings Account', 'EUR', 'saving', 'holiday fund', 'alice'),
    (3, 'Friend Loan', 'EUR', 'receivable', 'loan to bob', 'alice'),
    (4, 'Rent Owed', 'EUR', 'payable', 'owed to landlord', 'alice');

INSERT INTO categories (id, kind, name) VALUES
    (1, 'income', 'Salary'),
    (2, 'expense', 'Groceries'),
    (3, 'income', 'Interest'),
    (4, 'expense', 'Savings'),
    (5, 'income', 'Rent'),
    (6, 'expense', 'Rent'),
    (7, 'expense', 'Loan'),
    (8, 'income', 'Loan'),
    (9, 'transfer', 'Initial');

INSERT INTO transactions
    (id, date, description, kind, category_id, from_account_id, to_account_id, amount, target_amount)
VALUES
    (1, '2026-11-10', 'Opening Balance', 'transfer', 9, NULL, 1, 100.0, NULL),
    (2, '2026-11-10', 'Opening Balance', 'transfer', 9, NULL, 2, 500.0, NULL),
    (3, '2026-11-10', 'Salary to cash', 'income', 1, NULL, 1, 50.0, NULL),
    (4, '2026-11-11', 'Groceries', 'expense', 2, 1, NULL, 30.0, NULL),
    (5, '2026-11-12', 'Interest', 'income', 3, NULL, 2, 20.0, NULL),
    (6, '2026-11-13', 'Holiday fund', 'expense', 4, 2, NULL, 120.0, NULL),
    (7, '2026-11-14', 'Rent charge', 'income', 5, NULL, 4, 200.0, NULL),
    (8, '2026-11-15', 'Part payment', 'expense', 6, 4, NULL, 50.0, NULL),
    (9, '2026-12-01', 'Lend', 'expense', 7, 3, NULL, 75.0, NULL),
    (10, '2026-12-02', 'Bob repays a little', 'income', 8, NULL, 3, 25.0, NULL),
    (11, '2026-12-03', 'Lend again', 'expense', 7, 3, NULL, 10.0, NULL),
    (12, '2026-12-04', 'Bob repays', 'income', 8, NULL, 3, 75.0, NULL),
    (13, '2026-12-05', 'Bob repays again', 'income', 8, NULL, 3, 25.0, NULL);

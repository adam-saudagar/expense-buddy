-- Description-alias fixture: two coffee spellings merge under "Coffee".
PRAGMA foreign_keys = ON;

INSERT INTO currencies (code, rate_to_eur) VALUES ('EUR', 1.0);

INSERT INTO accounts (id, name, currency, kind, description, viewer)
VALUES (1, 'Bank Alpha', 'EUR', 'current', 'everyday', 'alice');

INSERT INTO categories (id, kind, name) VALUES
    (1, 'expense', 'Food'),
    (2, 'expense', 'Groceries'),
    (3, 'transfer', 'Initial');

INSERT INTO transactions
    (id, date, description, kind, category_id, from_account_id, to_account_id, amount, target_amount)
VALUES
    (1, '2026-11-03', 'Opening Balance', 'transfer', 3, NULL, 1, 1000.0, NULL),
    (2, '2026-11-03', 'Coffee Starbucks', 'expense', 1, 1, NULL, 4.5, NULL),
    (3, '2026-11-07', 'CCD coffee', 'expense', 1, 1, NULL, 3.0, NULL),
    (4, '2026-11-11', 'Groceries', 'expense', 2, 1, NULL, 12.0, NULL);

INSERT INTO description_aliases (description, group_name) VALUES
    ('Coffee Starbucks', 'Coffee'),
    ('CCD coffee', 'Coffee');

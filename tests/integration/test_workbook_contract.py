"""Read-only assertions that the workbook still matches the SKILL.md contract."""

from src.core.utils import clean_onedrive_path

REQUIRED_TABLES = [
    "ExpenseCategory",
    "IncomeCategory",
    "TransferCategory",
    "Accounts",
    "Transactions",
    "Viewers",
]


def _column_index(columns: list[str], needle: str) -> int:
    """
    Locates a column by a case-insensitive substring of its header.

    Input: the workbook's column headers and the substring to look for.
    Output: the index of the first matching column.
    """
    lowered = [str(c).lower() for c in columns]
    return next(i for i, c in enumerate(lowered) if needle in c)


def test_authenticated(service):
    assert service.is_authenticated()


def test_workbook_is_reachable_and_is_not_production(service, workbook_path):
    assert service.file_path == clean_onedrive_path(workbook_path)


def test_required_tables_exist(service):
    names = {t.get("name") for t in service.list_tables()}
    assert set(REQUIRED_TABLES) <= names


def test_transactions_columns_keep_their_positions(service):
    cols = service.get_table_columns("Transactions")
    assert len(cols) >= 8
    assert _column_index(cols, "date") == 0
    assert _column_index(cols, "descri") == 1
    assert _column_index(cols, "type") == 2
    assert _column_index(cols, "categor") == 3
    assert _column_index(cols, "from") == 4
    assert _column_index(cols, "to") == 5
    assert _column_index(cols, "amount") == 6
    assert _column_index(cols, "target") == 7


def test_accounts_columns_keep_their_positions(service):
    cols = service.get_table_columns("Accounts")
    assert len(cols) >= 8
    assert _column_index(cols, "account") == 0
    assert _column_index(cols, "currenc") == 1
    assert _column_index(cols, "initial") == 2
    assert _column_index(cols, "total in") == 3
    assert _column_index(cols, "total out") == 4
    assert _column_index(cols, "balance") == 5
    assert _column_index(cols, "descri") == 6
    assert _column_index(cols, "viewer") == 7


def test_category_tables_are_single_column_and_deduplicated(service):
    for table in ["ExpenseCategory", "IncomeCategory", "TransferCategory"]:
        values = [
            str(row[0]).strip()
            for row in service.get_table_rows(table, force_refresh=True)
            if row and str(row[0]).strip()
        ]
        assert len(service.get_table_columns(table)) == 1
        assert values, f"{table} is empty"
        assert len(values) == len(set(values)), f"{table} has duplicate categories"


def test_viewers_table_has_username_and_password(service):
    viewers = service.get_viewers(force_refresh=True)
    assert viewers, "Viewers table has no rows"
    assert all({"username", "password"} <= set(v) for v in viewers)


def test_exchange_rates_include_euro_as_base(service):
    rates = service.get_exchange_rates(force_refresh=True)
    assert rates.get("EUR") == 1.0
    assert all(isinstance(rate, float) and rate > 0 for rate in rates.values())

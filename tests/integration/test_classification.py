"""Read-only assertions that every account carries exactly one classification.

The workbook's four classification tables are the source of truth; these tests
pin the structural invariants the bot and web portal rely on instead of a
hardcoded snapshot of personal account names.
"""

KNOWN_TYPES = {"current", "recievable", "payable", "saving"}

CLASSIFICATION_TABLES = [
    ("CurrentTable", "current"),
    ("RecievableTable", "recievable"),
    ("PayableTable", "payable"),
    ("SavingTable", "saving"),
]


def test_every_account_is_classified_exactly_once(service):
    tables = _classified_names(service)
    accounts = {
        str(row[0]).strip().lower()
        for row in service.get_table_rows("Accounts", force_refresh=True)
        if row and str(row[0]).strip()
    }
    assert accounts <= set(tables), f"unclassified accounts: {sorted(accounts - set(tables))}"


def test_no_account_appears_in_two_classification_tables(service):
    seen, duplicates = set(), []
    for table, _ in CLASSIFICATION_TABLES:
        for row in service.get_table_rows(table, force_refresh=True):
            name = str(row[0]).strip().lower() if row and str(row[0]).strip() else None
            if not name:
                continue
            if name in seen:
                duplicates.append(name)
            seen.add(name)
    assert duplicates == []


def test_classification_helper_agrees_with_service(service):
    assert _classified_names(service) == service.get_account_types(force_refresh=True)


def test_service_only_reports_known_types(service):
    assert set(service.get_account_types(force_refresh=True).values()) <= KNOWN_TYPES


def test_admin_sees_every_account_row(service):
    admin_names = {a["name"] for a in service.get_viewer_accounts("admin", force_refresh=True)}
    all_names = {
        str(row[0]).strip()
        for row in service.get_table_rows("Accounts", force_refresh=True)
        if row and str(row[0]).strip()
    }
    assert admin_names == all_names


def test_viewers_only_see_their_own_accounts(service):
    viewers = [v["username"] for v in service.get_viewers(force_refresh=True) if v["username"].lower() != "admin"]
    for username in viewers:
        for account in service.get_viewer_accounts(username, force_refresh=True):
            assert account["viewer"] == username.strip().lower()


def test_perspective_flags_follow_account_type(service):
    for account in service.get_viewer_accounts("admin", force_refresh=True):
        assert account["is_positive_good"] is True
    viewers = [v["username"] for v in service.get_viewers(force_refresh=True) if v["username"].lower() != "admin"]
    for username in viewers:
        for account in service.get_viewer_accounts(username, force_refresh=True):
            expected = account["account_type"] not in ("recievable", "payable")
            assert account["is_positive_good"] is expected, account["name"]


def _classified_names(service) -> dict[str, str]:
    """
    Reads account classifications from the four classification tables.

    Input: the ExcelService bound to the workbook.
    Output: a dict mapping lowercased account name to its type
    (`current`, `recievable`, `payable` or `saving`).
    """
    classified: dict[str, str] = {}
    for table, account_type in CLASSIFICATION_TABLES:
        for row in service.get_table_rows(table, force_refresh=True):
            if row and str(row[0]).strip():
                classified[str(row[0]).strip().lower()] = account_type
    return classified



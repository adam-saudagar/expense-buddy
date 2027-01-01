from src.models.transaction import TransactionKind
from src.web.analytics_service import group_by_description

# Hand-computed from tests/fixtures/aliases, whose DescriptionAliases sheet names two
# descriptions as one group:
#
#   2026-11-03  Coffee Starbucks   4.5   table: Coffee
#   2026-11-07  CCD coffee         3.0   table: Coffee
#   2026-11-11  Groceries         12.0   not in the table
#
# With the table, "Coffee" holds both coffee rows: 4.5 + 3.0 = 7.50, and Groceries keeps
# its own row at 12.00, so Groceries sorts first (12.00 > 7.50).
# Without it the two descriptions do not reach the word-overlap rule — "coffee
# starbucks" and "ccd coffee" share one word of four (0.50) — so there are three groups.
# Both readings total 19.50: grouping moves rows between buckets, it never drops one.


def test_alias_table_merges_two_descriptions_into_one_group(aliases_repo):
    """Reads the fixture through the repository and checks the alias grouping."""
    account_names = [a.name for a in aliases_repo.get_viewer_accounts("alice")]
    transactions = [
        tx
        for tx in aliases_repo.get_viewer_transactions(account_names, is_admin=True)
        if tx.kind is TransactionKind.EXPENSE
    ]
    aliases = aliases_repo.get_description_aliases()
    assert aliases == [("Coffee Starbucks", "Coffee"), ("CCD coffee", "Coffee")]

    groups = group_by_description(transactions, aliases)
    assert [(g.label, g.count, g.total_eur) for g in groups] == [
        ("Groceries", 1, 12.0),
        ("Coffee", 2, 7.5),
    ]

    # The group holds both coffee rows, largest first.
    coffee = groups[1]
    assert [tx.description for tx in coffee.transactions] == ["Coffee Starbucks", "CCD coffee"]

    # Without the table the same rows stay apart, so the table is what merged them.
    ungrouped = group_by_description(transactions)
    assert sorted(g.label for g in ungrouped) == ["CCD coffee", "Coffee Starbucks", "Groceries"]
    assert sum(g.total_eur for g in ungrouped) == sum(g.total_eur for g in groups)

# Example template for expected_account_types.py
# Copy this file to `expected_account_types.py` and customize with your own accounts.
#
# Available account types:
#   - 'current'   : Checking accounts, cash, credit cards
#   - 'recievable': People who owe you money / IOUs
#   - 'payable'   : Money you owe to others
#   - 'saving'    : Savings accounts / reserves

EXPECTED_ACCOUNT_TYPES = {
    # Current
    "cash": "current",
    "credit card": "current",

    # Recievables
    "friend iou": "recievable",

    # Payables
    "partner payable": "payable",

    # Savings
    "savings reserve": "saving",
}

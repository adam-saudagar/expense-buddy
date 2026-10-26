"""
================================================================================
🧪 Test: Live Excel Account Types Verification
================================================================================

PURPOSE:
  Tests `ExcelService.get_account_types(force_refresh=True)` by querying the live
  Office 365 Excel workbook, dynamically mapping each account to its classification:
    - 'current'    : Checking accounts, cash, credit cards (from CurrentTable)
    - 'recievable' : People who owe you money / IOUs (from RecievableTable)
    - 'payable'    : Money you owe to others (from PayableTable)
    - 'saving'     : Savings accounts / reserves (from SavingTable)

  The discovered accounts are printed grouped by category and compared against
  `EXPECTED_ACCOUNT_TYPES` imported from `expected_account_types.py`.

USAGE:
  Run directly from your terminal:
    .venv/bin/python3 test_account_types.py

CONFIGURATION:
  Expected account classifications are stored in:
    `expected_account_types.py` (git-ignored for privacy)

  If running on a fresh setup without `expected_account_types.py`, copy the template:
    cp expected_account_types.example.py expected_account_types.py
  and fill in your expected accounts.
================================================================================
"""

import sys
from collections import defaultdict
from services.excel_service import ExcelService

# Attempt to load expected classifications from the git-ignored configuration file
try:
    from expected_account_types import EXPECTED_ACCOUNT_TYPES
except ImportError:
    EXPECTED_ACCOUNT_TYPES = None


def main():
    print("=" * 70)
    print("🧪 Test: get_account_types Live Excel Verification")
    print("=" * 70)

    try:
        service = ExcelService()
        print("\nCalling service.get_account_types(force_refresh=True)...")
        actual_types = service.get_account_types(force_refresh=True)

        if not actual_types:
            print("\n❌ Error: get_account_types returned empty dictionary!")
            sys.exit(1)

        print(f"\nDiscovered {len(actual_types)} account classifications from workbook:\n")

        # Group by category for clean readable display
        by_category = defaultdict(list)
        for acc, cat in sorted(actual_types.items()):
            by_category[cat].append(acc)

        for cat in ["current", "recievable", "payable", "saving"]:
            accs = by_category.get(cat, [])
            print(f"  📁 Category: {cat.upper()} ({len(accs)} accounts)")
            for acc in accs:
                print(f"     • {acc}")
            print()

        # Check against expected output if expected_account_types.py exists
        print("-" * 70)
        print("🔍 Checking Discovered Accounts Against Expected Output...")
        print("-" * 70)

        if EXPECTED_ACCOUNT_TYPES is None:
            print("⚠️ Notice: 'expected_account_types.py' not found.")
            print("   Comparison check skipped. To enable comparison assertions:")
            print("   1. Copy the example template:")
            print("        cp expected_account_types.example.py expected_account_types.py")
            print("   2. Update expected_account_types.py with your account names.")
            print("=" * 70)
            sys.exit(0)

        mismatches = []
        missing = []
        extra = []

        # Check expected accounts
        for acc, expected_type in EXPECTED_ACCOUNT_TYPES.items():
            acc_clean = acc.strip().lower()
            if acc_clean not in actual_types:
                missing.append(acc_clean)
            elif actual_types[acc_clean] != expected_type:
                mismatches.append(
                    f"'{acc_clean}': expected '{expected_type}', got '{actual_types[acc_clean]}'"
                )

        # Check for unexpected accounts
        expected_keys = {k.strip().lower() for k in EXPECTED_ACCOUNT_TYPES}
        for acc in actual_types:
            if acc not in expected_keys:
                extra.append(f"'{acc}' (type: {actual_types[acc]})")

        # Print check results
        if not mismatches and not missing and not extra:
            print("✅ ALL CHECKS PASSED!")
            print(f"   • Total verified: {len(actual_types)} accounts")
            print("   • All account types match expected classifications perfectly.")
            print("=" * 70)
            sys.exit(0)
        else:
            print("❌ VERIFICATION FAILED with discrepancies:")
            if missing:
                print(f"\n   Missing accounts ({len(missing)}):")
                for m in missing:
                    print(f"     - {m} (expected {EXPECTED_ACCOUNT_TYPES.get(m, 'unknown')})")
            if mismatches:
                print(f"\n   Type mismatches ({len(mismatches)}):")
                for mis in mismatches:
                    print(f"     - {mis}")
            if extra:
                print(f"\n   Unexpected extra accounts ({len(extra)}):")
                for e in extra:
                    print(f"     - {e}")
            print("=" * 70)
            sys.exit(1)

    except Exception as e:
        print(f"\n❌ Unexpected exception during test: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

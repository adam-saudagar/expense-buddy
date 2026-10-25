import sys
from services.excel_service import ExcelService, clean_onedrive_path
import config

def main():
    print("=" * 65)
    print("Expense Buddy - Microsoft 365 / Excel Connection Test")
    print("=" * 65)
    print(f"Target Excel Path in .env: {config.EXCEL_FILE_PATH}")
    cleaned_path = clean_onedrive_path(config.EXCEL_FILE_PATH)
    print(f"Interpreted OneDrive Path:  {cleaned_path}")
    print(f"Client ID:                  {config.MS_CLIENT_ID or '<Not set>'}")
    print("=" * 65)

    if not config.MS_CLIENT_ID or config.MS_CLIENT_ID == "your_azure_client_id_here":
        print("\n❌ Error: MS_CLIENT_ID is not configured in .env.")
        sys.exit(1)

    try:
        service = ExcelService()
        print("\n1. Authenticating with Microsoft Graph...")
        token = service.get_access_token()
        print("   ✅ Access token obtained successfully!")

        print("\n2. Searching your OneDrive for available Excel (.xlsx) files...")
        try:
            files = service.find_excel_files()
            if files:
                print(f"   Found {len(files)} Excel file(s) in your OneDrive:")
                for f in files:
                    mark = "👉" if f["path"] == cleaned_path else "  "
                    print(f"   {mark} Path: {f['path']}  (File: {f['name']})")
            else:
                print("   No .xlsx files found in your OneDrive.")
        except Exception as e:
            print(f"   ⚠️ Could not list files: {e}")

        print(f"\n3. Connecting to workbook at: '{cleaned_path}'...")
        tables = service.list_tables()
        table_names = [t.get("name") for t in tables]
        print(f"   ✅ Successfully connected! Found {len(tables)} tables: {table_names}")

        print("\n4. Checking required tables:")
        # Check ExpenseCategory
        if "ExpenseCategory" in table_names:
            cats = service.get_categories("ExpenseCategory")
            print(f"   ✅ ExpenseCategory ({len(cats)} items): {cats[:8]}")
        else:
            print("   ⚠️ Table 'ExpenseCategory' not found in workbook.")

        # Check Accounts
        if "Accounts" in table_names:
            accs = service.get_accounts("Accounts")
            print(f"   ✅ Accounts ({len(accs)} items): {accs}")
        else:
            print("   ⚠️ Table 'Accounts' not found in workbook.")

        # Check Transactions
        if "Transactions" in table_names:
            rows = service.get_table_rows("Transactions")
            print(f"   ✅ Transactions table detected ({len(rows)} existing rows).")
        else:
            print("   ⚠️ Table 'Transactions' not found in workbook.")

        print("\n" + "=" * 65)
        print("🎉 Step 3 verification SUCCESSFUL! Everything is ready for live logging.")
        print("=" * 65)

    except FileNotFoundError as fnf:
        print(f"\n❌ {fnf}")
        print("\nPlease check the file list above and set EXCEL_FILE_PATH in .env to the exact path shown.")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Error during Excel integration test: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()

import unittest
from datetime import datetime, timedelta
from src.core.utils import (
    clean_onedrive_path,
    excel_serial_to_date,
    get_current_datetime,
    parse_date_input,
    parse_serial_date,
)


class TestUtils(unittest.TestCase):
    def test_clean_onedrive_path(self):
        self.assertEqual(clean_onedrive_path("Expenses.xlsx"), "Expenses.xlsx")
        self.assertEqual(clean_onedrive_path("Documents/Finances/Expenses.xlsx"), "Documents/Finances/Expenses.xlsx")
        self.assertEqual(
            clean_onedrive_path("https://onedrive.live.com/personal/12345/Documents/Expenses.xlsx?auth=1"),
            "Documents/Expenses.xlsx",
        )

    def test_parse_date_input(self):
        now = get_current_datetime()
        self.assertEqual(parse_date_input("today"), now.strftime("%Y-%m-%d"))
        self.assertEqual(parse_date_input("yesterday"), (now - timedelta(days=1)).strftime("%Y-%m-%d"))
        self.assertEqual(parse_date_input("2d"), (now - timedelta(days=2)).strftime("%Y-%m-%d"))
        self.assertEqual(parse_date_input("3d_ago"), (now - timedelta(days=3)).strftime("%Y-%m-%d"))
        self.assertEqual(parse_date_input("2026-10-18"), "2026-10-18")
        self.assertEqual(parse_date_input("18/10/2026"), "2026-10-18")
        self.assertEqual(parse_date_input("18.10.2026"), "2026-10-18")
        self.assertEqual(parse_date_input("18-10-2026"), "2026-10-18")
        self.assertIsNone(parse_date_input("not-a-date"))

    def test_excel_serial_conversions(self):
        serial, dt = parse_serial_date("2026-10-18")
        self.assertEqual(dt.strftime("%Y-%m-%d"), "2026-10-18")
        self.assertEqual(excel_serial_to_date(serial), "2026-10-18")


if __name__ == "__main__":
    unittest.main()

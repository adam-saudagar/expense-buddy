import unittest
from src.core.formatting import (
    currency_symbol,
    format_currency,
    format_currency_amount,
    format_number,
)


class TestFormatting(unittest.TestCase):
    def test_currency_symbol(self):
        self.assertEqual(currency_symbol("EUR"), "€")
        self.assertEqual(currency_symbol("eur"), "€")
        self.assertEqual(currency_symbol("INR"), "₹")
        self.assertEqual(currency_symbol("USD"), "$")
        self.assertEqual(currency_symbol("CAD"), "CA$")
        self.assertEqual(currency_symbol("GBP"), "£")
        self.assertEqual(currency_symbol("XYZ"), "XYZ")

    def test_format_currency_amount(self):
        self.assertEqual(format_currency_amount(None), "N/A")
        self.assertEqual(format_currency_amount(12.5), "€12.50")
        self.assertEqual(format_currency_amount(1250.75, "USD"), "$1,250.75")
        self.assertEqual(format_currency_amount(100.0, "INR"), "₹100.00")
        self.assertEqual(format_currency_amount(50.0, "XYZ"), "XYZ 50.00")

    def test_format_currency(self):
        self.assertEqual(format_currency(1234.56, "EUR", is_admin=False), "€1,234.56")
        self.assertEqual(format_currency(-1234.56, "EUR", is_admin=False), "€1,234.56")
        self.assertEqual(format_currency(-1234.56, "EUR", is_admin=True), "-€1,234.56")
        self.assertEqual(format_currency(0.0, "EUR", is_admin=False), "€0.00")

    def test_format_number(self):
        self.assertEqual(format_number(12.34, is_admin=False), "12.34")
        self.assertEqual(format_number(-12.34, is_admin=False), "12.34")
        self.assertEqual(format_number(-12.34, is_admin=True), "-12.34")


if __name__ == "__main__":
    unittest.main()

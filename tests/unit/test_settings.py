import unittest
from datetime import datetime
from unittest.mock import patch, MagicMock
from zoneinfo import ZoneInfo
import tempfile
from pathlib import Path

from src.core import config
from src.core.utils import (
    resolve_timezone,
    get_timezone,
    get_current_datetime,
    get_current_date,
    parse_date_input,
)


class TestSettingsAndTimezone(unittest.TestCase):
    def test_resolve_timezone_valid_iana(self):
        self.assertEqual(resolve_timezone("Europe/Berlin"), "Europe/Berlin")
        self.assertEqual(resolve_timezone("Asia/Kolkata"), "Asia/Kolkata")
        self.assertEqual(resolve_timezone("UTC"), "UTC")

    def test_resolve_timezone_case_insensitive(self):
        self.assertEqual(resolve_timezone("europe/berlin"), "Europe/Berlin")
        self.assertEqual(resolve_timezone("asia/kolkata"), "Asia/Kolkata")
        self.assertEqual(resolve_timezone("utc"), "UTC")

    def test_resolve_timezone_abbreviations(self):
        self.assertEqual(resolve_timezone("IST"), "Asia/Kolkata")
        self.assertEqual(resolve_timezone("ist"), "Asia/Kolkata")
        self.assertIn(resolve_timezone("CET"), ["CET", "Europe/Berlin"])
        self.assertEqual(resolve_timezone("CEST"), "Europe/Berlin")
        self.assertIn(resolve_timezone("EST"), ["EST", "America/New_York"])
        self.assertIn(resolve_timezone("GMT"), ["GMT", "UTC"])

    def test_resolve_timezone_city_suffixes(self):
        self.assertEqual(resolve_timezone("Berlin"), "Europe/Berlin")
        self.assertEqual(resolve_timezone("Kolkata"), "Asia/Kolkata")

    def test_resolve_timezone_invalid(self):
        self.assertIsNone(resolve_timezone(""))
        self.assertIsNone(resolve_timezone("NonExistent/Place"))
        self.assertIsNone(resolve_timezone("12345"))

    def test_settings_persistence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_settings_file = Path(tmpdir) / "settings.json"
            with patch.object(config, "SETTINGS_FILE", test_settings_file):
                # Initial default
                self.assertEqual(config.get_timezone_name(), "Europe/Berlin")

                # Set new timezone
                config.set_timezone_name("Asia/Kolkata")
                self.assertEqual(config.get_timezone_name(), "Asia/Kolkata")

                # Verify file was written
                self.assertTrue(test_settings_file.exists())
                tz = config.get_setting("timezone")
                self.assertEqual(tz, "Asia/Kolkata")

    def test_get_current_date_respects_timezone(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            test_settings_file = Path(tmpdir) / "settings.json"
            with patch.object(config, "SETTINGS_FILE", test_settings_file):
                config.set_timezone_name("UTC")
                tz_utc = get_timezone()
                self.assertEqual(tz_utc.key, "UTC")

                config.set_timezone_name("Asia/Kolkata")
                tz_ist = get_timezone()
                self.assertEqual(tz_ist.key, "Asia/Kolkata")

                # Ensure get_current_date returns a valid YYYY-MM-DD
                date_str = get_current_date()
                parsed = datetime.strptime(date_str, "%Y-%m-%d")
                self.assertIsNotNone(parsed)

    def test_parse_date_input_today_yesterday(self):
        today_str = get_current_date()
        self.assertEqual(parse_date_input("today"), today_str)

        # Yesterday check
        yesterday_str = parse_date_input("yesterday")
        self.assertIsNotNone(yesterday_str)
        diff = (datetime.strptime(today_str, "%Y-%m-%d") - datetime.strptime(yesterday_str, "%Y-%m-%d")).days
        self.assertEqual(diff, 1)

    def test_settings_cog_has_no_aliases(self):
        from src.bot.cogs.settings import SettingsCog

        # Ensure setting_group exists with 'setting' as name
        self.assertTrue(hasattr(SettingsCog, "setting_group"))
        self.assertEqual(SettingsCog.setting_group.name, "setting")

        # Ensure timezone command exists under setting_group
        subcommand_names = [cmd.name for cmd in SettingsCog.setting_group.commands]
        self.assertIn("timezone", subcommand_names)

        # Ensure no aliases exist (no 'settings_group', no 'slash_timezone')
        self.assertFalse(hasattr(SettingsCog, "settings_group"))
        self.assertFalse(hasattr(SettingsCog, "slash_timezone"))


if __name__ == "__main__":
    unittest.main()

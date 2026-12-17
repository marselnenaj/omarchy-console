"""Every catalog has the English keys, the same placeholders and valid plural forms."""
import json
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lib"))
DIR = os.path.join(ROOT, "i18n")
PLACEHOLDER = re.compile(r"%\d")
# Characters phones and some fonts draw as colour emoji.
EMOJI = re.compile("[←-⇿⌀-⏿①-➿⬀-⯿©®™\U0001f000-\U0001ffff]")

def load(code):
    with open(os.path.join(DIR, code + ".json"), encoding="utf-8") as handle:
        return json.load(handle)


class Catalogs(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(DIR, "locales.json"), encoding="utf-8") as handle:
            self.codes = list(json.load(handle))
        self.en = load("en")

    def test_every_language_has_a_catalog(self):
        missing = [c for c in self.codes if not os.path.exists(os.path.join(DIR, c + ".json"))]
        self.assertEqual(missing, [])

    def test_same_keys_and_placeholders(self):
        for code in self.codes:
            catalog = load(code)
            with self.subTest(code=code):
                self.assertEqual(sorted(catalog), sorted(self.en))
                for key, value in self.en.items():
                    theirs = catalog[key]
                    if isinstance(value, dict):
                        self.assertIsInstance(theirs, dict, key)
                        self.assertIn("other", theirs, key)
                        for form in theirs.values():
                            self.assertEqual(sorted(PLACEHOLDER.findall(form)), sorted(PLACEHOLDER.findall(value["other"])), key)
                    else:
                        self.assertIsInstance(theirs, str, key)
                        self.assertTrue(theirs.strip(), key)
                        self.assertEqual(sorted(PLACEHOLDER.findall(theirs)), sorted(PLACEHOLDER.findall(value)), key)

    def test_no_emoji_characters(self):
        for code in self.codes:
            text = json.dumps(load(code), ensure_ascii=False)
            with self.subTest(code=code):
                self.assertIsNone(EMOJI.search(text))

    def test_plural_categories_are_cldr(self):
        allowed = {"zero", "one", "two", "few", "many", "other"}
        for code in self.codes:
            for key, value in load(code).items():
                if isinstance(value, dict):
                    self.assertLessEqual(set(value), allowed, (code, key))

    def test_player_ui_strings_exist_in_english(self):
        from consolecap import player
        missing = [k for k in player.UI_STRINGS if k not in self.en]
        self.assertEqual(missing, [], f"Missing UI_STRINGS keys in en.json: {missing}")
        self.assertIn("tip.hdcp.other", player.UI_STRINGS)
        self.assertIn("remote.waitingBody", player.UI_STRINGS)


if __name__ == "__main__":
    unittest.main()

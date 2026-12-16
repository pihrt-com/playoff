import unittest

import i18n


class I18nTests(unittest.TestCase):
    def test_all_catalogs_have_the_same_keys(self):
        expected = i18n.translation_keys(i18n.DEFAULT_LANGUAGE)
        self.assertTrue(expected)
        for code in i18n.LANGUAGES:
            self.assertEqual(i18n.translation_keys(code), expected)

    def test_unknown_language_falls_back_to_czech(self):
        self.assertEqual(i18n.normalize_language("fr-CA"), "cs")
        self.assertEqual(i18n.translate("fr", "common.save"), "Uložit")

    def test_missing_key_is_visible_to_developers(self):
        self.assertEqual(i18n.translate("en", "missing.key"), "missing.key")


if __name__ == "__main__":
    unittest.main()

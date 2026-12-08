import unittest

from shop.customers import display_name


class CustomerNameContractTests(unittest.TestCase):
    def test_plain_name(self):
        self.assertEqual(display_name("Ada Okafor"), "Ada Okafor")

    def test_padded_name_is_trimmed(self):
        self.assertEqual(display_name("  Ada Okafor  "), "Ada Okafor")

    def test_empty_is_guest(self):
        self.assertEqual(display_name(""), "Guest")

    def test_whitespace_is_guest(self):
        self.assertEqual(display_name("   "), "Guest")

    def test_none_is_guest(self):
        self.assertEqual(display_name(None), "Guest")

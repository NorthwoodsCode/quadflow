import unittest

from shop.customers import display_name


class CustomerNameTests(unittest.TestCase):
    def test_plain_name(self):
        self.assertEqual(display_name("Ada Okafor"), "Ada Okafor")

    def test_missing_name_is_guest(self):
        self.assertEqual(display_name(None), "Guest")

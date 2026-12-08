import unittest

from app.greeting import greet


class BaselineTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(greet(), "Hello, World!")

    def test_name(self):
        self.assertEqual(greet("Brandon"), "Hello, Brandon!")


if __name__ == "__main__":
    unittest.main()

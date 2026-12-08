import unittest

from shop.refunds import refund_cents


class RefundTests(unittest.TestCase):
    def test_one_third_returned(self):
        self.assertEqual(refund_cents(1000, 1, 3), 333)

    def test_full_return(self):
        self.assertEqual(refund_cents(1000, 3, 3), 1000)

    def test_returning_more_than_bought_is_rejected(self):
        with self.assertRaises(ValueError):
            refund_cents(1000, 4, 3)

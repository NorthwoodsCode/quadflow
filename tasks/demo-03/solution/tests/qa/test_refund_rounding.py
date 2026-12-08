import unittest

from shop.refunds import refund_cents


class RefundRoundingTests(unittest.TestCase):
    def test_one_third(self):
        self.assertEqual(refund_cents(1000, 1, 3), 333)

    def test_two_thirds(self):
        self.assertEqual(refund_cents(1000, 2, 3), 667)

    def test_half_cent_rounds_up_small(self):
        self.assertEqual(refund_cents(5, 1, 2), 3)

    def test_half_cent_rounds_up_large(self):
        self.assertEqual(refund_cents(1001, 1, 2), 501)

    def test_full_return(self):
        self.assertEqual(refund_cents(1000, 3, 3), 1000)

    def test_nothing_returned(self):
        self.assertEqual(refund_cents(1000, 0, 3), 0)

    def test_result_is_an_integer(self):
        self.assertIs(type(refund_cents(1001, 1, 2)), int)

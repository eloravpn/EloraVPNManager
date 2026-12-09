# tests/test_topup_bonus.py
import unittest

from src.topup.bonus import BonusRule, calculate_bonus, parse_toman_amount

RULE = BonusRule(threshold=500_000, percent=15)


class TestCalculateBonus(unittest.TestCase):
    def test_worked_example_rows(self):
        # Spec section 6.2
        self.assertEqual(calculate_bonus(600_000, RULE), 90_000)
        self.assertEqual(calculate_bonus(480_000, RULE), 0)
        self.assertEqual(calculate_bonus(520_000, RULE), 78_000)
        self.assertEqual(calculate_bonus(500_000, RULE), 0)   # strict threshold
        self.assertEqual(calculate_bonus(512_345, RULE), 76_851)  # floor
        self.assertEqual(calculate_bonus(500_001, RULE), 75_000)  # just above, floored

    def test_no_threshold_means_no_bonus(self):
        self.assertEqual(calculate_bonus(600_000, BonusRule(None, 15)), 0)

    def test_zero_or_null_percent_means_no_bonus(self):
        self.assertEqual(calculate_bonus(600_000, BonusRule(500_000, 0)), 0)
        self.assertEqual(calculate_bonus(600_000, BonusRule(500_000, None)), 0)

    def test_zero_threshold_bonuses_any_positive_amount(self):
        self.assertEqual(calculate_bonus(1_000, BonusRule(0, 10)), 100)

    def test_non_positive_amount_raises(self):
        with self.assertRaises(ValueError):
            calculate_bonus(0, RULE)


class TestParseTomanAmount(unittest.TestCase):
    def test_persian_digits_and_separators(self):
        self.assertEqual(parse_toman_amount("۵۰۰٬۰۰۰"), 500_000)

    def test_arabic_digits(self):
        self.assertEqual(parse_toman_amount("٥٠٠,٠٠٠"), 500_000)

    def test_ascii_with_commas_and_spaces(self):
        self.assertEqual(parse_toman_amount(" 500,000 "), 500_000)

    def test_invalid_inputs_return_none(self):
        for bad in ["abc", "0", "-5", "1.5", "", "1234567890123"]:
            self.assertIsNone(parse_toman_amount(bad), bad)


if __name__ == "__main__":
    unittest.main()

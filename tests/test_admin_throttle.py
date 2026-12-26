import unittest

from src.admins.throttle import Throttle


class ThrottleTest(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.throttle = Throttle(clock=lambda: self.now)

    def fail(self, times, username="sara", address="1.1.1.1", **kw):
        return [self.throttle.begin(username, address, **kw).wait for _ in range(times)]

    def test_five_tries_then_30_seconds_then_double(self):
        self.assertEqual(self.fail(6), [0, 0, 0, 0, 0, 30])
        for wait in (60, 120, 240, 480, 900, 900):
            self.now += 900
            self.assertEqual(self.fail(2), [0, wait])

    def test_the_wait_counts_down_and_is_never_zero_early(self):
        self.fail(5)
        self.now += 29.5
        self.assertEqual(self.fail(1), [1])
        self.now += 0.5
        self.assertEqual(self.fail(1), [0])

    def test_another_address_or_name_is_free(self):
        self.fail(5)
        self.assertEqual(self.fail(1, address="2.2.2.2"), [0])
        self.assertEqual(self.fail(1, username="reza"), [0])

    def test_success_clears_the_pair(self):
        self.fail(4)
        self.throttle.succeed("SARA", "1.1.1.1")
        self.assertEqual(self.fail(5), [0] * 5)

    def test_a_pair_is_forgotten_after_an_hour(self):
        self.fail(5)
        self.now += 3601
        self.assertEqual(self.fail(5), [0] * 5)

    def test_forged_addresses_hit_the_username_limit(self):
        waits = [self.throttle.begin("sara", f"10.0.0.{i}").wait for i in range(51)]
        self.assertEqual(waits[:50], [0] * 50)
        self.assertEqual(waits[50], 900)
        self.assertEqual(self.fail(1, address="9.9.9.9", limit_username=False), [0])

    def test_the_username_limit_ends_after_15_minutes(self):
        for i in range(50):
            self.throttle.begin("sara", f"10.0.0.{i}")
        self.now += 901
        self.assertEqual(self.fail(1, address="9.9.9.9"), [0])

    def test_right_passwords_do_not_use_up_the_username_limit(self):
        for _ in range(60):
            self.assertEqual(self.fail(1), [0])
            self.throttle.succeed("sara", "1.1.1.1")

    def test_report_once_per_username_in_15_minutes(self):
        def reports(times):
            return [self.throttle.begin("sara", "1.1.1.1").report for _ in range(times)]

        self.assertEqual(reports(9).count(True), 1)
        self.now += 901
        self.assertEqual(reports(9).count(True), 1)

    def test_memory_is_bounded(self):
        small = Throttle(clock=lambda: self.now, max_entries=100)
        for i in range(1000):
            small.begin(f"u{i}", "1.1.1.1")
        self.assertLessEqual(small.size(), 200)  # 100 pairs and 100 usernames


if __name__ == "__main__":
    unittest.main()

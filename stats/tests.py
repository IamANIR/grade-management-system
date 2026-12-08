from django.test import TestCase

# Create your tests here.
from django.test import SimpleTestCase
from stats.services import trend

class TrendTest(SimpleTestCase):
    def test_clear_increase_is_up(self):
        label, percent = trend(10, 12)
        self.assertEqual(label, "UP")
        self.assertAlmostEqual(percent, 20.0)

    def test_clear_decrease_is_down(self):
        label, percent = trend(12, 10)
        self.assertEqual(label, "DOWN")
        self.assertAlmostEqual(percent, -16.67)

    def test_increase_of_exactly_half_point_is_stable(self):
        label, percent = trend(10, 10.5)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, 5.0)

    def test_increase_under_half_point_is_stable(self):
        label, percent = trend(10, 10.3)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, 3.0)

    def test_old_zero_is_up_with_no_percent(self):
        label, percent = trend(0, 10)
        self.assertEqual(label, "UP")
        self.assertIsNone(percent)

    def test_decrease_of_exactly_half_point_is_stable(self):
        label, percent = trend(10, 9.5)
        self.assertEqual(label, "STABLE")
        self.assertAlmostEqual(percent, -5.0)

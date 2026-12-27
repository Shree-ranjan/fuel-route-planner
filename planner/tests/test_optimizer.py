import random
from unittest import TestCase

from planner.services.errors import NoFeasiblePlan
from planner.services.optimizer import plan_purchases


def brute_force(miles, prices, total, max_range, penalty):
    """Exact answer by trying every whole-unit fuel level at every stop (mpg=1)."""
    inf = float("inf")
    x = [*miles, total]
    level = [0.0] + [inf] * max_range  # level[f] = least cost to arrive with f left
    for i, price in enumerate(prices):
        after = list(level)
        for have, cost in enumerate(level):
            for f in range(have + 1, max_range + 1):
                fee = penalty if i else 0
                after[f] = min(after[f], cost + (f - have) * price + fee)
        gap = x[i + 1] - x[i]
        level = [after[f + gap] if f + gap <= max_range else inf
                 for f in range(max_range + 1)]
    return min(level)


class OptimizerTests(TestCase):
    def plan(self, miles, prices, total, max_range=500, mpg=10, penalty=0.0):
        return plan_purchases(miles, prices, total, max_range, mpg, penalty)

    def test_short_trip_buys_only_what_it_needs(self):
        [stop] = self.plan([0], [3.0], 100)
        self.assertAlmostEqual(stop.gallons, 10)
        self.assertAlmostEqual(stop.cost, 30)

    def test_buys_little_before_a_cheaper_station(self):
        stops = self.plan([0, 100], [4.0, 3.0], 400)
        self.assertEqual([round(s.gallons, 6) for s in stops], [10, 30])

    def test_fills_up_before_expensive_stations(self):
        stops = self.plan([0, 300], [3.0, 4.0], 600)
        self.assertEqual([round(s.gallons, 6) for s in stops], [50, 10])

    def test_penalty_removes_a_stop_that_saves_pennies(self):
        self.assertEqual(len(self.plan([0, 100], [3.01, 3.0], 400)), 2)
        self.assertEqual(len(self.plan([0, 100], [3.01, 3.0], 400, penalty=5)), 1)

    def test_gap_of_exactly_the_range_is_feasible(self):
        self.assertEqual(len(self.plan([0, 500], [3.0, 3.0], 1000)), 2)

    def test_gap_beyond_the_range_is_not(self):
        with self.assertRaises(NoFeasiblePlan):
            self.plan([0, 501], [3.0, 3.0], 900)

    def test_matches_brute_force(self):
        rng = random.Random(7)
        solved = 0
        for _ in range(1500):
            total, max_range = rng.randint(5, 45), rng.randint(4, 14)
            count = rng.randint(0, min(9, total - 1))
            miles = [0, *sorted(rng.sample(range(1, total), count))]
            prices = [rng.randint(1, 9) for _ in miles]
            penalty = rng.choice([0, 0, 2, 7])
            expected = brute_force(miles, prices, total, max_range, penalty)
            if expected == float("inf"):
                with self.assertRaises(NoFeasiblePlan):
                    self.plan(miles, prices, total, max_range, 1, penalty)
                continue
            solved += 1
            stops = self.plan(miles, prices, total, max_range, 1, penalty)
            cost = sum(s.cost for s in stops)
            fees = penalty * sum(1 for s in stops if s.index)
            self.assertAlmostEqual(cost + fees, expected, places=6)
            # The purchases must also be drivable: replay the trip.
            fuel, bought = 0.0, {s.index: s.gallons for s in stops}
            self.assertEqual(len(bought), len(stops))
            for i, mile in enumerate(miles):
                fuel += bought.get(i, 0)
                self.assertLessEqual(fuel, max_range + 1e-6)
                fuel -= (miles[i + 1] if i + 1 < len(miles) else total) - mile
                self.assertGreaterEqual(fuel, -1e-6)
            self.assertAlmostEqual(fuel, 0, places=6)
        self.assertGreater(solved, 500)

"""Minimum-cost refuelling along a line of stations.

The truck starts empty at stop 0 (the origin), so every gallon burned is paid
for. In an optimal plan, on leaving a stop the tank is either completely full or
holds just enough to reach the next stop empty: if it were in between, moving a
gallon to the cheaper of the two stops would cost no more. So two values per
stop are enough:

    empty[i] = least cost to arrive at i with an empty tank
    full[i]  = least cost to leave i with a full tank

`stop_penalty` is added per stop so a plan never makes an extra stop to save
pennies. It steers the choice only and is not part of the reported cost.
Runs in O(stops x stops in range).
"""
from dataclasses import dataclass

from .errors import NoFeasiblePlan

INF = float("inf")
EPS = 1e-9


@dataclass(frozen=True)
class Purchase:
    index: int
    gallons: float
    cost: float


def plan_purchases(miles, prices, total_miles, max_range, mpg, stop_penalty=0.0):
    """Choose where to buy and how much.

    miles/prices describe the stops in ascending order, with miles[0] == 0.
    """
    x = [*miles, total_miles]
    p = [price / mpg for price in prices]  # dollars per mile
    end = len(miles)
    empty = [INF] * (end + 1)
    full = [INF] * (end + 1)
    empty_from = [None] * (end + 1)  # (previous stop, stop filled before it or None)
    full_from = [None] * (end + 1)  # stop filled before this one, or None
    empty[0] = 0.0

    lo = 0
    for i in range(end):
        while x[i] - x[lo] > max_range + EPS:
            lo += 1
        penalty = stop_penalty if i else 0.0

        # Leave i full, having arrived empty or straight from a fill-up at k.
        full[i] = empty[i] + penalty + p[i] * max_range
        for k in range(lo, i):
            cost = full[k] + penalty + p[i] * (x[i] - x[k])
            if cost < full[i]:
                full[i], full_from[i] = cost, k

        # Leave i with just enough to reach j. A fill-up at k only counts when
        # its tank would not have reached j; k's that qualify grow with j.
        best_k, best_value, k = None, INF, lo
        for j in range(i + 1, end + 1):
            if x[j] - x[i] > max_range + EPS:
                break
            while k < i and x[j] - x[k] >= max_range:
                value = full[k] - p[i] * x[k]
                if value < best_value:
                    best_k, best_value = k, value
                k += 1
            for cost, source in (
                (empty[i] + penalty + p[i] * (x[j] - x[i]), None),
                (best_value + penalty + p[i] * (x[j] - max_range), best_k),
            ):
                if cost < empty[j]:
                    empty[j], empty_from[j] = cost, (i, source)

    if empty[end] == INF:
        gap, at = max((b - a, a) for a, b in zip(x, x[1:]))
        raise NoFeasiblePlan(
            f"The price list has no station near the route between mile {at:.0f} and "
            f"mile {at + gap:.0f}. That {gap:.0f}-mile gap is longer than the "
            f"{max_range:g}-mile range."
        )
    return _purchases(x, prices, end, max_range, mpg, empty_from, full_from)


def _purchases(x, prices, end, max_range, mpg, empty_from, full_from):
    """Walk the recorded choices backwards into a list of purchases."""
    bought = []  # (stop, miles of fuel)
    j = end
    while j != 0:
        i, k = empty_from[j]
        bought.append((i, x[j] - x[i] if k is None else x[j] - x[k] - max_range))
        while k is not None:
            i, k = k, full_from[k]
            bought.append((i, max_range if k is None else x[i] - x[k]))
        j = i
    return [
        Purchase(i, fuel / mpg, fuel / mpg * prices[i])
        for i, fuel in reversed(bought)
        if fuel > 1e-6
    ]

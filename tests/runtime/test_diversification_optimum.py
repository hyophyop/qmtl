"""Verify the 3-sleeve objective by enumerating a polygon, without the kernel's QP transform."""

from copy import deepcopy
from fractions import Fraction
from random import Random

from scripts.dispatch_cases import case


def minimum(matrix, previous, caps, group, turnover):
    # With three weights of fixed sum the one-way turnover is the largest
    # absolute change. A cap on B+C is a lower bound on A.
    total = sum(previous)
    low = [max(0, p - turnover) for p in previous]
    low[0] = max(low[0], total - group)
    high = [min(p + turnover, c) for p, c in zip(previous, caps, strict=True)]

    def inside(amounts):
        return sum(amounts) == total and all(
            a <= x <= b for a, x, b in zip(low, amounts, high, strict=True)
        )

    def inner(x, y):
        return sum(x[i] * matrix[i][j] * y[j] for i in range(3) for j in range(3))

    # Solve the two normal equations after substituting C = total - A - B.
    first, second, origin = (1, 0, -1), (0, 1, -1), (0, 0, total)
    a, b, c = inner(first, first), inner(first, second), inner(second, second)
    g, h = -inner(first, origin), -inner(second, origin)
    det = a * c - b * b
    x, y = Fraction(c * g - b * h, det), Fraction(a * h - b * g, det)
    free = [x, y, total - x - y]
    if inside(free):
        return free

    # Minimize the one-dimensional polynomial on each edge including its endpoints.
    candidates = []
    for i in range(3):
        j, k = (i + 1) % 3, (i + 2) % 3
        for bound in (low[i], high[i]):
            start = max(low[j], total - bound - high[k])
            end = min(high[j], total - bound - low[k])
            if start > end:
                continue
            point, direction = [0] * 3, [0] * 3
            point[i], point[k] = bound, total - bound
            direction[j], direction[k] = 1, -1
            unconstrained = Fraction(-inner(point, direction), inner(direction, direction))
            point[j] = max(start, min(end, unconstrained))
            point[k] -= point[j]
            if inside(point):
                candidates.append(point)
    return min(candidates, key=lambda w: inner(w, w), default=None)


def test_constrained_solutions_match_all_faces(engine):
    data, _ = case("maximum_diversification")
    rng = Random(2273)
    for _ in range(384):
        sample = deepcopy(data["sample"])
        factors = []
        for i, history in enumerate(sample["series"]):
            # Equal sums of squares, one independent component per strategy.
            loadings = [rng.choice((-1, 1)) * v for v in rng.sample([1, 2, 3], 3)]
            loadings.extend(int(j == i) for j in range(3))
            factors.append(loadings)
            deviations = [sign * v for v in loadings for sign in (1, -1)]
            for row, change in zip(history["periods"], deviations, strict=True):
                row[3] = 5 + change

        def dot(x, y):
            return sum(a * b for a, b in zip(x, y, strict=True))

        matrix = [[dot(x, y) for x in factors] for y in factors]
        turnover = rng.choice((0, 12, 26, 40, 60, 120))
        x, y = sorted(rng.sample(range(1, 120), 2))
        prior = [x, y - x, 120 - y]
        caps = [rng.randrange(20, 121) for _ in prior]
        group = rng.randrange(40, 121)
        sample.update(
            risk_bps=10, turnover=turnover, previous=prior, caps=caps, groups=[[["B", "C"], group]]
        )
        best = minimum(matrix, prior, caps, group, turnover)
        result = engine("diversification", **sample)
        if best is None:
            assert result["reason"] == "infeasible" and result["limits"] == prior
        else:
            assert result["status"] == "optimal"
            assert result["continuous"]["weights_e12"] == [v * 10**12 // 120 for v in best]
            assigned = result["limits"]
            assert sum(assigned) == 120 and assigned[1] + assigned[2] <= group
            assert all(0 <= v <= c for v, c in zip(assigned, caps, strict=True))
            assert sum(abs(p - v) for p, v in zip(prior, assigned, strict=True)) <= 2 * turnover

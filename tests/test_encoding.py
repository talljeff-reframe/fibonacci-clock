"""Independent exhaustive arithmetic and selection oracle."""

from collections import defaultdict
from itertools import product
import unittest
from fibonacci_clock.encoding import Colour, ClockTime, candidates, decode, select_pattern

WEIGHTS = (1, 1, 2, 3, 5, 8)
ORACLE = defaultdict(list)
SCORES = {}
for raw in product(range(6), repeat=6):
    totals = [sum(w for w, c in zip(WEIGHTS, raw) if c == i) for i in range(6)]
    h, m = totals[1]+totals[2], (totals[2]+totals[3])*5+totals[4]-totals[5]
    if 1 <= h <= 12 and 0 <= m < 60:
        p = tuple(Colour(c) for c in raw)
        ORACLE[h, m].append(p)
        SCORES[p] = (totals[5], totals[4], totals[2])


class EncodingTests(unittest.TestCase):
    def test_complete_candidates(self):
        """Compare all candidate sets, order, arithmetic, and coverage counts."""
        self.assertEqual(len(ORACLE), 720)
        self.assertEqual(sum(map(len, ORACLE.values())), 28016)
        self.assertEqual((min(map(len, ORACLE.values())), max(map(len, ORACLE.values()))), (6, 80))
        self.assertEqual(sum(min(SCORES[p][0] for p in ps)>0 for ps in ORACLE.values()), 13)
        for time, patterns in ORACLE.items():
            self.assertEqual(candidates(ClockTime(*time)), tuple(patterns))
            for p in patterns:
                self.assertEqual(decode(p), time)

    def test_examples_and_errors(self):
        """Exercise published examples and invalid public inputs."""
        self.assertEqual(decode(tuple(Colour(c) for c in (5,3,0,2,4,1))), (11,24))
        self.assertEqual(select_pattern(ClockTime(11,24)), tuple(Colour(c) for c in (1,4,1,2,1,4)))
        self.assertEqual(decode((Colour.PURPLE,)*6), (0,-20))
        for value in (True, 1.0, '1'):
            with self.assertRaises(TypeError): ClockTime(value,0)
        for pair in ((0,0),(13,0),(1,-1),(1,60)):
            with self.assertRaises(ValueError): ClockTime(*pair)
        for p, error in [([],TypeError),((Colour.RED,),ValueError),((0,)*6,TypeError)]:
            with self.assertRaises(error): decode(p)
            with self.assertRaises(error): select_pattern(ClockTime(1,0),p)
        with self.assertRaises(TypeError): candidates((1,0))


def hour_test(hour):
    """Partition exhaustive predecessor coverage into short test cases."""
    def test(self):
        """Compare selection with independent priorities for an entire hour."""
        for minute in range(60):
            ps = ORACLE[hour,minute]
            time = ClockTime(hour,minute)
            self.assertEqual(select_pattern(time), min(ps,key=lambda p:(SCORES[p],p)))
            prior_time = (hour,minute-1) if minute else (hour-1 or 12,59)
            previous_patterns = ORACLE[prior_time] + [(c,)*6 for c in Colour] + ps
            for previous in previous_patterns:
                expected = min(ps,key=lambda p:(SCORES[p],sum(a!=b for a,b in zip(p,previous)),p))
                self.assertEqual(select_pattern(time,previous),expected)
    return test


for hour in range(1,13):
    setattr(EncodingTests, f'test_selection_hour_{hour:02}', hour_test(hour))

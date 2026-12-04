"""Independent colour-distribution oracle for the Qt-free Pretty selector."""

from collections import Counter
from itertools import permutations
from random import Random
import unittest
from unittest.mock import Mock
from fibonacci_clock import modes
from fibonacci_clock.encoding import ClockTime, Colour, candidates, decode

# All integer partitions of six, explicitly ordered by variety then balance.
PREFERENCE = ((1, 1, 1, 1, 1, 1), (2, 1, 1, 1, 1), (2, 2, 1, 1),
              (3, 1, 1, 1), (2, 2, 2), (3, 2, 1), (4, 1, 1),
              (3, 3), (4, 2), (5, 1), (6,))


class PrettyTests(unittest.TestCase):
    def test_all_times_and_tied_choices(self):
        """Every time offers precisely its independent winning set to uniform choice."""
        rng = Mock(spec=Random)
        for hour in range(1, 13):
            for minute in range(60):
                time = ClockTime(hour, minute)
                options = candidates(time)
                groups = [[] for _ in PREFERENCE]
                for pattern in options:
                    distribution = tuple(sorted(Counter(pattern).values(), reverse=True))
                    groups[PREFERENCE.index(distribution)].append(pattern)
                winners = tuple(next(group for group in groups if group))
                for previous in (None, options[0], winners[-1], (Colour.WHITE,) * 6):
                    rng.choice.return_value = winners[-1]
                    self.assertEqual(modes.select('pretty', time, previous, rng), winners[-1])
                    self.assertEqual(rng.choice.call_args.args, (winners,))
                # Each tied member can be returned, including the previous pattern.
                for winner in winners:
                    rng.choice.return_value = winner
                    chosen = modes.select('pretty', time, winner, rng)
                    self.assertEqual(chosen, winner)
                    self.assertEqual(decode(chosen), (hour, minute))

    def test_distribution_order(self):
        """The explicit hierarchy prioritizes variety over any repetition penalty."""
        patterns = [tuple(colour for colour, count in zip(Colour, distribution)
                          for _ in range(count)) for distribution in PREFERENCE]
        scores = [modes._pretty_score(pattern) for pattern in patterns]
        self.assertEqual(scores, sorted(scores))
        self.assertEqual(len(set(scores)), len(PREFERENCE))

    def test_colour_and_tile_symmetry(self):
        """White and all other colours have equal weight at every tile position."""
        pattern = (Colour.WHITE, Colour.WHITE, Colour.RED, Colour.RED, Colour.BLUE, Colour.GREEN)
        expected = modes._pretty_score(pattern)
        for order in permutations(Colour):
            self.assertEqual(modes._pretty_score(tuple(order[c] for c in pattern)), expected)
        for arranged in set(permutations(pattern)):
            self.assertEqual(modes._pretty_score(arranged), expected)

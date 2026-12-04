"""Pure time arithmetic and deterministic colour selection."""

from dataclasses import dataclass
from enum import IntEnum
from functools import cache
from itertools import product
from typing import TypeAlias


class Colour(IntEnum):
    WHITE = 0
    RED = 1
    BLUE = 2
    GREEN = 3
    YELLOW = 4
    PURPLE = 5


Pattern: TypeAlias = tuple[Colour, Colour, Colour, Colour, Colour, Colour]
VALUES = (1, 1, 2, 3, 5, 8)
CONTRIBUTIONS = ((0, 0), (1, 0), (1, 5), (0, 5), (0, 1), (0, -1))


@dataclass(frozen=True)
class ClockTime:
    hour: int  # Twelve-hour display value.
    minute: int  # Minute within the hour.

    def __post_init__(self):
        """Reject malformed civil-time inputs."""
        if any(not isinstance(v, int) or isinstance(v, bool)
               for v in (self.hour, self.minute)):
            raise TypeError('Time fields must be integers')
        if not 1 <= self.hour <= 12 or not 0 <= self.minute <= 59:
            raise ValueError('Time is outside display ranges')


def decode(pattern: Pattern) -> tuple[int, int]:
    """Return raw hour and minute totals without normalization."""
    _validate(pattern)
    return tuple(sum(v * CONTRIBUTIONS[c][axis] for v, c in zip(VALUES, pattern))
                 for axis in (0, 1))


def candidates(time: ClockTime) -> tuple[Pattern, ...]:
    """Return every valid pattern in canonical order."""
    if not isinstance(time, ClockTime):
        raise TypeError('Expected ClockTime')
    result = _index()[time]
    if not result:
        raise RuntimeError('Time has no representation')
    return result


def select_pattern(time: ClockTime, previous: Pattern | None = None) -> Pattern:
    """Prefer readability, then minimum changes, then canonical order."""
    options = candidates(time)
    if previous is not None:
        _validate(previous)
    return min(options, key=lambda p: (
        _readability(p),
        sum(a != b for a, b in zip(p, previous)) if previous else 0, p))


def _validate(pattern):
    """Enforce the positional pattern contract."""
    if not isinstance(pattern, tuple):
        raise TypeError('Pattern must be a tuple')
    if len(pattern) != 6:
        raise ValueError('Pattern must contain six colours')
    if any(not isinstance(c, Colour) for c in pattern):
        raise TypeError('Pattern members must be Colour values')


@cache
def _readability(pattern):
    """Cache the three time-independent readability totals."""
    return tuple(sum(v for v, c in zip(VALUES, pattern) if c == colour)
                 for colour in (Colour.PURPLE, Colour.YELLOW, Colour.BLUE))


@cache
def _index():
    """Enumerate the bounded state space once per process."""
    buckets = {ClockTime(h, m): [] for h in range(1, 13) for m in range(60)}
    for pattern in product(Colour, repeat=6):
        h, m = decode(pattern)
        if 1 <= h <= 12 and 0 <= m <= 59:
            buckets[ClockTime(h, m)].append(pattern)
    return {time: tuple(items) for time, items in buckets.items()}

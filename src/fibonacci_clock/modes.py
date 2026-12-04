"""Qt-independent clock-mode definitions and pattern selection."""

from collections.abc import Callable
from dataclasses import dataclass
from random import Random
from types import MappingProxyType

from .encoding import ClockTime, Colour, Pattern, candidates, decode, select_pattern

Selector = Callable[[ClockTime, Pattern | None, Random], Pattern]
DEFAULT_MODE = 'easy_reading'


@dataclass(frozen=True)
class ClockMode:
    label: str  # User-facing menu label.
    selector: Selector  # Complete valid-pattern selection policy.


def easy_reading(time: ClockTime, previous: Pattern | None, rng: Random) -> Pattern:
    """Prefer readability and then minimal changes using canonical ordering."""
    return select_pattern(time, previous)


def random_pattern(time: ClockTime, previous: Pattern | None, rng: Random) -> Pattern:
    """Choose uniformly from all valid patterns, independently of history."""
    return rng.choice(candidates(time))


def pretty_pattern(time: ClockTime, previous: Pattern | None, rng: Random) -> Pattern:
    """Choose uniformly among the most varied, then most balanced patterns."""
    scored = tuple((_pretty_score(pattern), pattern) for pattern in candidates(time))
    best = min(score for score, _ in scored)
    return rng.choice(tuple(pattern for score, pattern in scored if score == best))


MODES = MappingProxyType({
    'easy_reading': ClockMode('Easy Reading', easy_reading),
    'random': ClockMode('Random', random_pattern),
    'pretty': ClockMode('Pretty', pretty_pattern),
})


def select(mode: str, time: ClockTime, previous: Pattern | None, rng: Random) -> Pattern:
    """Dispatch a mode and enforce the shared valid-time output contract."""
    pattern = MODES[mode].selector(time, previous, rng)
    if decode(pattern) != (time.hour, time.minute):
        raise RuntimeError('Clock mode returned a pattern for a different time')
    return pattern


def _pretty_score(pattern: Pattern) -> tuple[int, tuple[int, ...]]:
    """Minimize missing variety first, then the largest colour repetitions."""
    counts = tuple(pattern.count(colour) for colour in Colour)
    return -sum(count > 0 for count in counts), tuple(sorted(counts, reverse=True))

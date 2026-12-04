"""Qt-independent clock-mode definitions and pattern selection."""

from collections.abc import Callable
from dataclasses import dataclass
from random import Random
from types import MappingProxyType

from .encoding import ClockTime, Pattern, candidates, decode, select_pattern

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


MODES = MappingProxyType({
    'easy_reading': ClockMode('Easy Reading', easy_reading),
    'random': ClockMode('Random', random_pattern),
})


def select(mode: str, time: ClockTime, previous: Pattern | None, rng: Random) -> Pattern:
    """Dispatch a mode and enforce the shared valid-time output contract."""
    pattern = MODES[mode].selector(time, previous, rng)
    if decode(pattern) != (time.hour, time.minute):
        raise RuntimeError('Clock mode returned a pattern for a different time')
    return pattern

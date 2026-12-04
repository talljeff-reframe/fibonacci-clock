"""Clock lifecycle coordination on the Qt GUI thread."""

from pathlib import Path
from dataclasses import dataclass
import sys
from random import Random
from PySide6.QtCore import QObject, QTimer, Qt, QEvent, QDateTime
from .encoding import ClockTime, candidates
from . import modes, settings
from .window import ClockWindow, reconcile, screen_snapshots


@dataclass(frozen=True)
class TimeSample:
    time: ClockTime  # Minute-level input for the Fibonacci selector.
    second: int  # Civil second, from 0 through 59.
    millisecond: int  # Fraction of that second, from 0 through 999.

    def __post_init__(self):
        """Validate a coherent local-time sample at the provider boundary."""
        if not isinstance(self.time, ClockTime):
            raise TypeError('Expected ClockTime')
        for value, maximum in ((self.second, 59), (self.millisecond, 999)):
            if type(value) is not int:
                raise TypeError('Time components must be integers')
            if not 0 <= value <= maximum:
                raise ValueError('Time component outside range')


class ClockController(QObject):
    def __init__(self, app,  # Existing GUI application and event loop.
                 time_provider=None,  # Injectable local civil-time source.
                 settings_path: Path | None = None,  # Isolated storage for tests.
                 rng: Random | None = None):  # Injectable process-local random source.
        """Assemble model, window, and persistence before publication."""
        super().__init__()
        self.app = app  # Application whose exit status this controller owns.
        self.path = settings_path if settings_path is not None else settings.default_path()  # Storage destination.
        self.time_provider = time_provider or local_time  # Fresh local-time sampler.
        self.stopping = False  # Idempotence guard across all quit paths.
        self.window = None  # Created after startup model selection.
        self.timer = QTimer(self)  # One pending wall-clock boundary refresh.
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.sample)
        self._screens = set()  # Screens already connected to geometry notifications.
        self.rng = rng if rng is not None else Random()  # Shared randomness for selectors.
        result = settings.load(self.path)
        self.mode = result.settings.mode if result.settings else modes.DEFAULT_MODE  # Active mode identifier.
        self.seconds_display = result.settings.seconds_display if result.settings else 'none'  # Strip placement.
        self.digital_time = result.settings.digital_time if result.settings else False  # Overlay visibility.
        geometry = reconcile(result.settings.geometry if result.settings else None, screen_snapshots())
        candidates(ClockTime(12, 0))
        initial = self.time_provider()
        self.display_time = initial.time  # Minute represented by the published pattern.
        self.second = initial.second  # Second captured together with that minute.
        self.pattern = modes.select(self.mode, self.display_time, None, self.rng)  # Complete immutable display state.
        self.window = ClockWindow(self.pattern, geometry,
                                  tuple((key, value.label) for key, value in modes.MODES.items()),
                                  self.mode)
        self.window.set_display(self.pattern, self.second, self.seconds_display,
                                    self.display_time, self.digital_time)
        self.window.digital_requested.connect(self.change_digital_time)
        self.window.seconds_requested.connect(self.change_seconds_display)
        self.window.quit_requested.connect(self.shutdown)
        self.window.mode_requested.connect(self.change_mode)
        if result.status != settings.LoadStatus.VALID:
            settings.save(self.path, settings.AppSettings(geometry, self.mode, self.seconds_display, self.digital_time))
        app.installEventFilter(self)
        app.applicationStateChanged.connect(self._activation)
        app.screenAdded.connect(self._screen_change)
        app.screenRemoved.connect(self._screen_change)
        self._connect_screens()

    def start(self):
        """Refresh immediately, show the clock, and arm the next boundary."""
        self.sample()
        self.window.show()

    def _publish(self, current, force_pattern=False, force_layout=False):
        """Install one sample atomically, selecting colours only when necessary."""
        minute_changed = current.time != self.display_time
        second_changed = current.second != self.second
        if minute_changed or force_pattern:
            self.pattern = modes.select(self.mode, current.time, self.pattern, self.rng)
        self.display_time, self.second = current.time, current.second
        if minute_changed or force_pattern or force_layout or (second_changed and (self.seconds_display != 'none' or self.digital_time)):
            self.window.set_display(self.pattern, self.second, self.seconds_display,
                                    self.display_time, self.digital_time)

    def _schedule(self):
        """Replace the deadline using a fresh wall-clock reading after work."""
        if not self.stopping:
            self.timer.start(next_tick_delay(self.time_provider().millisecond))

    def sample(self):
        """Publish current civil time and schedule the next second boundary."""
        if self.stopping:
            return
        self._publish(self.time_provider())
        self._schedule()

    def change_mode(self, mode):
        """Apply a distinct mode immediately and persist current preferences."""
        if self.stopping or mode == self.mode:
            return
        self.mode = mode
        self._publish(self.time_provider(), force_pattern=True)
        self.window.set_mode(mode)
        self._save_settings()
        self._schedule()

    def change_seconds_display(self, layout):
        """Apply and save a seconds layout without rerandomizing the minute."""
        if self.stopping or layout == self.seconds_display:
            return
        if layout not in settings.SECONDS_DISPLAYS:
            raise ValueError('Unknown seconds display')
        self.seconds_display = layout
        self._publish(self.time_provider(), force_layout=True)
        self._save_settings()
        self._schedule()

    def change_digital_time(self, enabled):
        """Refresh and persist the overlay without reselecting unchanged minutes."""
        if self.stopping or enabled == self.digital_time:
            return
        self.digital_time = enabled
        self._publish(self.time_provider(), force_layout=True)
        self._save_settings()
        self._schedule()

    def _save_settings(self):
        """Persist a complete record using the live reconciled window geometry."""
        geometry = reconcile(self.window.record(), screen_snapshots())
        settings.save(self.path, settings.AppSettings(geometry, self.mode, self.seconds_display, self.digital_time))

    def shutdown(self):
        """Save reconciled live geometry once, then exit successfully."""
        if self.stopping:
            return
        self.stopping = True
        self.timer.stop()
        self.window.end_drag()
        self._save_settings()
        self.window.finish_close()
        self.app.exit(0)

    def fatal(self, error):
        """Terminate on an unexpected failure without additional writes."""
        print(f'Fibonacci Clock failed: {error}', file=sys.stderr)
        self.stopping = True
        self.timer.stop()
        if self.window:
            self.window.finish_close()
        from .diagnostics import show_fatal
        show_fatal(error)
        self.app.exit(1)

    def eventFilter(self, watched, event):
        """Route OS application quit through the same save path."""
        if watched is self.app and event.type() == QEvent.Type.Quit and not self.stopping:
            self.shutdown()
            return True
        return False

    def _activation(self, state):
        """Refresh immediately after returning to the application."""
        if state == Qt.ApplicationState.ApplicationActive:
            self.sample()

    def _connect_screens(self):
        """Subscribe once to each current screen's geometry changes."""
        for screen in self.app.screens():
            if screen not in self._screens:
                screen.availableGeometryChanged.connect(self._screen_change)
                self._screens.add(screen)

    def _screen_change(self, *args):
        """Discard obsolete drag anchors and reconcile desktop placement."""
        if self.stopping:
            return
        self._screens.intersection_update(self.app.screens())
        self._connect_screens()
        self.window.end_drag()
        self.window.apply_geometry(reconcile(self.window.record(), screen_snapshots()))


def local_time() -> TimeSample:
    """Read current OS-local civil time without caching its timezone."""
    value = QDateTime.currentDateTime().time()
    return TimeSample(ClockTime(value.hour() % 12 or 12, value.minute()),
                      value.second(), value.msec())


def next_tick_delay(millisecond: int) -> int:
    """Target five milliseconds into the next whole wall-clock second."""
    return 1000 - millisecond + 5

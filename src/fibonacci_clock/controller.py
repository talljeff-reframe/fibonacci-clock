"""Clock lifecycle coordination on the Qt GUI thread."""

from pathlib import Path
import sys
from random import Random
from PySide6.QtCore import QObject, QTimer, Qt, QEvent, QDateTime
from .encoding import ClockTime, candidates
from . import modes, settings
from .window import ClockWindow, reconcile, screen_snapshots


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
        self.timer = QTimer(self)  # Periodic wall-clock sampler.
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.sample)
        self._screens = set()  # Screens already connected to geometry notifications.
        self.rng = rng if rng is not None else Random()  # Shared randomness for selectors.
        result = settings.load(self.path)
        self.mode = result.settings.mode if result.settings else modes.DEFAULT_MODE  # Active mode identifier.
        geometry = reconcile(result.settings.geometry if result.settings else None, screen_snapshots())
        candidates(ClockTime(12, 0))
        self.display_time = self.time_provider()  # Time represented by the published pattern.
        self.pattern = modes.select(self.mode, self.display_time, None, self.rng)  # Complete immutable display state.
        self.window = ClockWindow(self.pattern, geometry,
                                  tuple((key, value.label) for key, value in modes.MODES.items()),
                                  self.mode)
        self.window.quit_requested.connect(self.shutdown)
        self.window.mode_requested.connect(self.change_mode)
        if result.status != settings.LoadStatus.VALID:
            settings.save(self.path, settings.AppSettings(geometry, self.mode))
        app.installEventFilter(self)
        app.applicationStateChanged.connect(self._activation)
        app.screenAdded.connect(self._screen_change)
        app.screenRemoved.connect(self._screen_change)
        self._connect_screens()

    def start(self):
        """Show initialized state and begin sampling."""
        self.window.show()
        self.timer.start()

    def sample(self):
        """Replace the display only when its civil minute changes."""
        if self.stopping:
            return
        current = self.time_provider()
        if current != self.display_time:
            pattern = modes.select(self.mode, current, self.pattern, self.rng)
            self.display_time, self.pattern = current, pattern
            self.window.set_pattern(pattern)

    def change_mode(self, mode):
        """Apply a distinct mode immediately and persist its current preferences."""
        if self.stopping or mode == self.mode:
            return
        current = self.time_provider()
        pattern = modes.select(mode, current, self.pattern, self.rng)
        self.mode, self.display_time, self.pattern = mode, current, pattern
        self.window.set_mode(mode)
        self.window.set_pattern(pattern)
        self._save_settings()

    def _save_settings(self):
        """Persist a complete record using the live reconciled window geometry."""
        geometry = reconcile(self.window.record(), screen_snapshots())
        settings.save(self.path, settings.AppSettings(geometry, self.mode))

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


def local_time():
    """Read current OS-local civil time without caching its timezone."""
    value = QDateTime.currentDateTime().time()
    return ClockTime(value.hour() % 12 or 12, value.minute())

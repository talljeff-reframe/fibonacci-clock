"""Binary seconds, dynamic deadlines, and preference integration."""

import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from fibonacci_clock.controller import ClockController, TimeSample, local_time, next_tick_delay
from fibonacci_clock.encoding import ClockTime, decode
from fibonacci_clock import modes, settings

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


class SecondsTests(unittest.TestCase):
    def setUp(self):
        """Create isolated preferences and a fully controlled wall clock."""
        self.temp = TemporaryDirectory()  # Test-only settings directory.
        self.path = Path(self.temp.name) / 'geometry.json'  # Isolated destination.
        self.now = TimeSample(ClockTime(11, 59), 59, 900)  # Injectable wall-clock sample.
        self.c = ClockController(APP, lambda: self.now, self.path)  # Controller under test.

    def tearDown(self):
        """Stop the deadline and release the GUI without persisting user data."""
        self.c.timer.stop()
        self.c.window.finish_close()
        APP.removeEventFilter(self.c)
        self.c.window.deleteLater()
        self.c.deleteLater()
        APP.sendPostedEvents()
        self.temp.cleanup()

    def test_deadlines_all_milliseconds(self):
        """Every valid fractional second targets next-second millisecond five."""
        for ms in range(1000):
            delay = next_tick_delay(ms)
            self.assertEqual(ms + delay, 1005)
            self.assertGreater(delay, 0)
        self.assertTrue(self.c.timer.isSingleShot())
        first = TimeSample(ClockTime(11, 59), 59, 700)
        after_work = TimeSample(ClockTime(11, 59), 59, 803)
        with patch.object(self.c, 'time_provider', side_effect=[first, after_work]):
            self.c.sample()
        self.assertEqual(self.c.timer.interval(), 202)
        self.c.shutdown()
        with patch.object(self.c.timer, 'start') as start:
            self.c.sample()
            self.c._schedule()
            self.c.change_seconds_display('right')
            start.assert_not_called()

    def test_sample_contract_and_single_read(self):
        """Validate sample components and read all fields from one OS snapshot."""
        from PySide6.QtCore import QDateTime, QDate, QTime
        with patch('fibonacci_clock.controller.QDateTime') as date_time:
            date_time.currentDateTime.return_value = QDateTime(QDate(2026, 12, 4), QTime(23, 59, 58, 987))
            self.assertEqual(local_time(), TimeSample(ClockTime(11, 59), 58, 987))
            date_time.currentDateTime.assert_called_once_with()
        for time, second, ms, error in (
                (None, 0, 0, TypeError), (ClockTime(1, 0), True, 0, TypeError),
                (ClockTime(1, 0), 0, False, TypeError), (ClockTime(1, 0), 60, 0, ValueError),
                (ClockTime(1, 0), -1, 0, ValueError), (ClockTime(1, 0), 0, 1000, ValueError),
                (ClockTime(1, 0), 0, -1, ValueError)):
            with self.assertRaises(error):
                TimeSample(time, second, ms)

    def test_activation_and_preferences_replace_deadline(self):
        """Each immediate refresh restarts the single timer exactly once."""
        self.c.sample()
        self.now = TimeSample(ClockTime(11, 59), 59, 990)
        with patch.object(self.c.timer, 'start', wraps=self.c.timer.start) as start:
            self.c._activation(Qt.ApplicationState.ApplicationActive)
            self.c.change_seconds_display('right')
            self.c.change_mode('random')
            self.assertEqual(start.call_count, 3)
            self.assertTrue(all(call.args == (15,) for call in start.call_args_list))
        self.assertTrue(self.c.timer.isActive())
        self.assertEqual(len(self.c.findChildren(type(self.c.timer))), 1)

    def test_seconds_keep_pattern_and_hidden_seconds_do_not_repaint(self):
        """Minute selectors remain independent of seconds in both modes."""
        for mode in modes.MODES:
            self.c.change_mode(mode)
            self.c.change_seconds_display('right')
            original = self.c.pattern
            with patch('fibonacci_clock.modes.select', wraps=modes.select) as select:
                for second in range(60):
                    self.now = TimeSample(ClockTime(11, 59), second, 100)
                    self.c.sample()
                    self.assertIs(self.c.pattern, original)
                    self.assertEqual(self.c.window.second, second)
                select.assert_not_called()
            self.c.change_seconds_display('none')
            with patch.object(self.c.window, 'update') as repaint:
                self.now = TimeSample(ClockTime(11, 59), 0, 500)
                self.c.sample()
                repaint.assert_not_called()

    def test_rollovers_and_clock_jumps(self):
        """Minute and seconds publication always comes from the same sample."""
        self.c.change_seconds_display('bottom')
        for time, second in ((ClockTime(12, 0), 0), (ClockTime(1, 0), 0),
                             (ClockTime(7, 23), 47), (ClockTime(6, 22), 4)):
            self.now = TimeSample(time, second, 5)
            self.c.sample()
            self.assertEqual(decode(self.c.window.pattern), (time.hour, time.minute))
            self.assertEqual(self.c.window.second, second)
            self.assertEqual(self.c.timer.interval(), 1000)
        self.c.fatal(RuntimeError('test shutdown'))
        self.assertFalse(self.c.timer.isActive())
        self.c.sample()
        self.assertFalse(self.c.timer.isActive())

    def test_menu_save_defaults_and_restore(self):
        """Menu requests save immediately and an existing record defaults off."""
        original_geometry = self.c.window.record()
        for layout in ('right', 'bottom', 'none'):
            self.c.window.seconds_actions[layout].trigger()
            self.assertEqual(self.c.seconds_display, layout)
            self.assertEqual(self.c.window.record(), original_geometry)
            self.assertEqual(settings.load(self.path).settings.seconds_display, layout)
            self.assertEqual(sum(a.isChecked() for a in self.c.window.seconds_actions.values()), 1)
        record = json.loads(self.path.read_text())
        record.pop('seconds_display')
        self.path.write_text(json.dumps(record))
        self.assertEqual(settings.load(self.path).settings.seconds_display, 'none')
        for value in ('invalid', True, None, []):
            self.path.write_text(json.dumps({**record, 'seconds_display': value}))
            self.assertEqual(settings.load(self.path).status, settings.LoadStatus.UNUSABLE)
        self.c.change_seconds_display('bottom')
        other = ClockController(APP, lambda: self.now, self.path)
        try:
            self.assertEqual(other.seconds_display, 'bottom')
            self.assertTrue(other.window.seconds_actions['bottom'].isChecked())
        finally:
            other.window.finish_close()
            APP.removeEventFilter(other)
            other.deleteLater()

    def test_same_layout_and_save_failure(self):
        """Same-option requests are inert and failed writes retain active layout."""
        with patch('fibonacci_clock.settings.save', return_value=False) as save:
            self.c.change_seconds_display('none')
            save.assert_not_called()
            self.c.change_seconds_display('right')
            self.assertEqual(self.c.window.seconds_display, 'right')
            self.c.shutdown()
            self.assertEqual(save.call_count, 2)
            self.assertEqual(save.call_args.args[1].seconds_display, 'right')

    def test_real_timer_rollover(self):
        """A real single-shot deadline paints seconds just after a boundary."""
        self.c.change_seconds_display('right')
        self.c.start()
        self.c.timer.stop()
        start = monotonic()
        boundary = start + 0.15
        def clock():
            """Advance civil time with monotonic elapsed time for this test."""
            elapsed = monotonic() - start
            if elapsed < 0.15:
                return TimeSample(ClockTime(11, 59), 59, min(999, 850 + int(elapsed*1000)))
            return TimeSample(ClockTime(12, 0), 0, min(999, int((elapsed-0.15)*1000)))
        self.c.time_provider = clock
        arrivals = []
        self.c.window.painted.connect(lambda p: arrivals.append((monotonic(), decode(p), self.c.window.second)))
        self.c.sample()
        while not any(t == (12, 0) for _, t, _ in arrivals) and monotonic()-start < 1.5:
            QTest.qWait(5)
        timestamp, _, second = next(item for item in arrivals if item[1] == (12, 0))
        self.assertEqual(second, 0)
        self.assertGreaterEqual(timestamp, boundary)
        self.assertLess(timestamp-boundary, 0.5)

    def test_native_seconds_menu(self):
        """Mouse selection of the submenu applies and saves a layout."""
        self.c.window.show()
        menu = self.c.window.context_menu.actions()[1].menu()
        menu.popup(self.c.window.pos())
        QTest.qWait(20)
        action = self.c.window.seconds_actions['bottom']
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton, pos=menu.actionGeometry(action).center())
        self.assertEqual(self.c.seconds_display, 'bottom')
        self.assertEqual(settings.load(self.path).settings.seconds_display, 'bottom')

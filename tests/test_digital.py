"""Digital overlay rendering, publication, menu, and persistence checks."""

import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QFontInfo
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from fibonacci_clock.controller import ClockController, TimeSample
from fibonacci_clock.encoding import ClockTime, decode
from fibonacci_clock import modes, settings
from fibonacci_clock.window import digital_text, digital_geometry, paint_digital_time

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


class DigitalTests(unittest.TestCase):
    def setUp(self):
        """Isolate wall time and storage from the user's clock."""
        self.temp = TemporaryDirectory()  # Temporary preference directory.
        self.path = Path(self.temp.name) / 'geometry.json'  # Test storage.
        self.now = TimeSample(ClockTime(11, 59), 59, 900)  # Controlled sample.
        self.c = ClockController(APP, lambda: self.now, self.path)  # Subject.

    def tearDown(self):
        """Release timers and windows without touching user preferences."""
        self.c.timer.stop()
        self.c.window.finish_close()
        APP.removeEventFilter(self.c)
        self.c.window.deleteLater()
        self.c.deleteLater()
        APP.sendPostedEvents()
        self.temp.cleanup()

    def test_format_and_rollover(self):
        """Leading zeros and coherent minute rollover use the published sample."""
        self.c.change_digital_time(True)
        for hour, minute, second, expected in ((12, 0, 0, '12:00:00'),
                (1, 2, 3, '01:02:03'), (12, 59, 59, '12:59:59'), (1, 0, 0, '01:00:00')):
            self.now = TimeSample(ClockTime(hour, minute), second, 5)
            self.c.sample()
            w = self.c.window
            self.assertEqual(digital_text(w.display_time, w.second), expected)
            self.assertEqual(decode(w.pattern), (hour, minute))

    def test_independent_displays_and_modes(self):
        """All display combinations preserve the minute pattern on second ticks."""
        for mode in modes.MODES:
            self.c.change_mode(mode)
            for layout in settings.SECONDS_DISPLAYS:
                self.c.change_seconds_display(layout)
                for enabled in (True, False):
                    self.c.change_digital_time(enabled)
                    pattern = self.c.pattern
                    self.now = TimeSample(self.now.time, (self.now.second + 1) % 60, 10)
                    with patch('fibonacci_clock.modes.select') as select, patch.object(self.c.window, 'update') as update:
                        self.c.sample()
                        select.assert_not_called()
                        self.assertEqual(update.call_count, int(enabled or layout != 'none'))
                    self.assertIs(self.c.pattern, pattern)

    def test_toggle_save_restore_and_failure(self):
        """Toggle immediately, retain geometry, save, restore, and retry failure."""
        geometry = self.c.window.record()
        self.c.window.digital_action.trigger()
        self.assertTrue(self.c.digital_time)
        self.assertTrue(self.c.window.digital_action.isChecked())
        self.assertEqual(self.c.window.record(), geometry)
        self.assertEqual(self.c.timer.interval(), 105)
        self.assertTrue(settings.load(self.path).settings.digital_time)
        other = ClockController(APP, lambda: self.now, self.path)
        try:
            self.assertTrue(other.window.digital_action.isChecked())
            self.assertTrue(other.window.digital_time)
        finally:
            other.window.finish_close()
            APP.removeEventFilter(other)
            other.window.deleteLater()
            other.deleteLater()
        with patch('fibonacci_clock.settings.save', return_value=False) as save:
            self.c.change_digital_time(True)
            save.assert_not_called()
            self.c.change_digital_time(False)
            self.assertFalse(self.c.window.digital_time)
            self.c.shutdown()
            self.assertEqual(save.call_count, 2)

    def test_defaults_and_invalid_records(self):
        """An absent flag defaults off; invalid flags invalidate the whole record."""
        record = json.loads(self.path.read_text())
        record.pop('digital_time')
        self.path.write_text(json.dumps(record))
        result = settings.load(self.path)
        self.assertFalse(result.settings.digital_time)
        self.assertEqual(result.settings.geometry, self.c.window.record())
        for value in (0, 1, 'true', None, []):
            self.path.write_text(json.dumps({**record, 'digital_time': value}))
            self.assertEqual(settings.load(self.path).status, settings.LoadStatus.UNUSABLE)

    def test_native_menu(self):
        """A mouse click on the checkable action enables and saves the overlay."""
        self.c.window.show()
        menu = self.c.window.context_menu
        menu.popup(self.c.window.pos())
        QTest.qWait(20)
        QTest.mouseClick(menu, Qt.MouseButton.LeftButton,
                         pos=menu.actionGeometry(self.c.window.digital_action).center())
        self.assertTrue(self.c.window.digital_time)
        self.assertTrue(settings.load(self.path).settings.digital_time)

    def test_geometry_and_rendering(self):
        """Keep white text inside its black box and clear of both strip layouts."""
        for width, height in ((260, 160), (650, 400), (1001, 201), (301, 901), (401, 401)):
            for dpr in (1, 1.5, 2):
                for layout in settings.SECONDS_DISPLAYS:
                    rect, font = digital_geometry(width, height, dpr, layout)
                    self.assertTrue(QFontInfo(font).fixedPitch())
                    self.assertGreaterEqual(rect.left(), 0)
                    self.assertGreaterEqual(rect.top(), 0)
                    self.assertLessEqual(rect.right(), width * (15/16 if layout == 'right' else 1))
                    self.assertLessEqual(rect.bottom(), height * (15/16 if layout == 'bottom' else 1))
                    image = QImage(round(width*dpr), round(height*dpr), QImage.Format.Format_RGB32)
                    image.setDevicePixelRatio(dpr)
                    image.fill(Qt.GlobalColor.red)
                    painter = QPainter(image)
                    paint_digital_time(painter, ClockTime(12, 58), 37, width, height, dpr, layout)
                    painter.end()
                    # Inspect the small overlay rather than scanning the full canvas.
                    colours = {image.pixelColor(x, y).name()
                               for x in range(int(rect.left()*dpr)+1, int(rect.right()*dpr)-1)
                               for y in range(int(rect.top()*dpr)+1, int(rect.bottom()*dpr)-1)}
                    self.assertIn('#000000', colours)
                    self.assertIn('#ffffff', colours)
                    self.assertNotIn('#ff0000', colours)
                    self.assertEqual(image.pixelColor(0, 0).name(), '#ff0000')
                    self.assertEqual(digital_geometry(width, height, dpr, layout), (rect, font))

    def test_timer_to_digital_paint(self):
        """The shared timer advances visible digital seconds without a binary strip."""
        from time import monotonic
        self.c.change_digital_time(True)
        self.c.start()
        self.c.timer.stop()
        start = monotonic()
        boundary = start + 0.15

        def clock():
            """Advance one controlled civil-time sample with elapsed time."""
            remaining = boundary - monotonic()
            if remaining > 0:
                return TimeSample(ClockTime(11, 59), 59, max(0, 999-int(remaining*1000)))
            return TimeSample(ClockTime(12, 0), 0, min(999, int(-remaining*1000)))

        self.c.time_provider = clock
        arrivals = []
        w = self.c.window
        w.painted.connect(lambda p: arrivals.append((monotonic(), digital_text(w.display_time, w.second))))
        self.c.sample()
        while not any(text == '12:00:00' for _, text in arrivals) and monotonic()-start < 1.5:
            QTest.qWait(5)
        arrival = next(stamp for stamp, text in arrivals if text == '12:00:00')
        self.assertGreaterEqual(arrival, boundary)
        self.assertLess(arrival-boundary, 0.5)

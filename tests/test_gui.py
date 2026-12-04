"""Geometry, controller, and bounded Qt integration checks."""

import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest.mock import patch
import unittest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from fibonacci_clock.controller import ClockController, TimeSample
from fibonacci_clock.encoding import ClockTime, decode
from fibonacci_clock.settings import Geometry, load, save
from fibonacci_clock.window import Screen, reconcile, resize_geometry, visible_move, hit_region

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)
SCREEN = Screen(0,0,1920,1080,True)


class GeometryTests(unittest.TestCase):
    def test_independent_axes_and_anchors(self):
        """Each edge affects only its axis; corners preserve opposite anchors."""
        original = Geometry(100, 100, 650, 400)
        for region in ('l', 'r', 't', 'b', 'lt', 'rt', 'lb', 'rb'):
            with self.subTest(region=region):
                result = resize_geometry(original, region, 65, -41, SCREEN)
                expected_width = 585 if 'l' in region else 715 if 'r' in region else 650
                expected_height = 441 if 't' in region else 359 if 'b' in region else 400
                self.assertEqual((result.width, result.height), (expected_width, expected_height))
                self.assertEqual(result.x + result.width if 'l' in region else result.x,
                                 750 if 'l' in region else 100)
                self.assertEqual(result.y + result.height if 't' in region else result.y,
                                 500 if 't' in region else 100)
        self.assertEqual(resize_geometry(original, 'rb', -999, -999, SCREEN),
                         Geometry(100, 100, 260, 160))
        self.assertEqual(resize_geometry(original, 'rb', 0.5, 0.5, SCREEN),
                         Geometry(100, 100, 651, 401))
        self.assertEqual(hit_region(1, 1, 650, 400), 'lt')
        self.assertEqual(hit_region(300, 200, 650, 400), '')

    def test_screen_reconciliation(self):
        """Restore arbitrary shapes and fit removed or unusually small screens."""
        self.assertEqual(reconcile(None, [SCREEN]), Geometry(635, 340, 650, 400))
        small = Screen(-100, -100, 130, 80, True)
        self.assertEqual(reconcile(Geometry(999, 999, 500, 900), [small]),
                         Geometry(-100, -100, 130, 80))
        tall = Geometry(100, 100, 301, 701)
        self.assertEqual(reconcile(tall, [SCREEN]), tall)
        moved = visible_move(Geometry(5000, 5000, 650, 400), [SCREEN])
        self.assertLessEqual(moved.x, 1888)
        self.assertLessEqual(moved.y, 1048)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        """Build a clock against temporary settings and mutable fake time."""
        self.temp=TemporaryDirectory()  # Isolated settings root.
        self.path=Path(self.temp.name)/'.fibonacci-clock'/'geometry.json'  # Test storage path.
        self.time=ClockTime(11,59)  # Mutable injected civil time.
        self.controller=ClockController(APP,lambda:TimeSample(self.time, 0, 750),self.path)  # Lifecycle under test.

    def tearDown(self):
        """Release Qt resources and isolated settings after each case."""
        self.controller.timer.stop()
        self.controller.window.finish_close()
        APP.removeEventFilter(self.controller)
        self.controller.deleteLater()
        APP.sendPostedEvents()
        self.temp.cleanup()

    def test_transitions_and_shutdown(self):
        """Sample repeated, skipped, backward, and rollover times atomically."""
        self.assertTrue(self.path.exists())
        for time in (ClockTime(11,59),ClockTime(12,0),ClockTime(1,0),ClockTime(8,42),ClockTime(7,1)):
            self.time=time
            self.controller.sample()
            self.assertEqual(decode(self.controller.window.pattern),(time.hour,time.minute))
        before=self.controller.pattern
        self.controller.sample()
        self.assertIs(self.controller.pattern,before)
        self.controller.shutdown()
        self.assertTrue(self.controller.stopping)
        self.assertIsNotNone(load(self.path).settings.geometry)

    def test_valid_startup_preserved_and_invalid_repaired(self):
        """Only missing or unusable records are replaced at startup."""
        records = (
            ('{"version":2,"x":-9999,"y":0,"width":301,"height":701}', True),
            ('{"version":1,"x":0,"y":0,"scale":50}', False),
            ('{broken', False),
        )
        for data, valid in records:
            self.path.write_text(data)
            other = ClockController(APP, lambda: TimeSample(self.time, 0, 750), self.path)
            if valid:
                self.assertEqual(self.path.read_text(), data)
                self.assertEqual(other.window.record().width, 301)
            else:
                import json
                self.assertEqual(json.loads(self.path.read_text())['version'], 2)
                self.assertEqual(load(self.path).settings.geometry, other.window.record())
            other.window.finish_close()
            APP.removeEventFilter(other)
            other.deleteLater()

    def test_arbitrary_shape_survives_shutdown_and_restart(self):
        """Persist both dimensions and restore an unconstrained aspect ratio."""
        from fibonacci_clock.window import screen_snapshots
        expected = reconcile(Geometry(10, 20, 303, 607), screen_snapshots())
        self.controller.window.apply_geometry(expected)
        self.controller.shutdown()
        other = ClockController(APP, lambda: TimeSample(self.time, 0, 750), self.path)
        self.assertEqual(other.window.record(), expected)
        other.window.finish_close()
        APP.removeEventFilter(other)
        other.deleteLater()

    def test_write_failure_retry_and_fatal(self):
        """Failed initial saves are retried; fatal shutdown does not save."""
        self.path.unlink()
        with patch('fibonacci_clock.settings.save',return_value=False) as writer:
            other=ClockController(APP,lambda:TimeSample(self.time, 0, 750),self.path)
            other.shutdown()
            self.assertEqual(writer.call_count,2)
        APP.removeEventFilter(other)
        other.deleteLater()
        with patch('fibonacci_clock.settings.save') as writer:
            self.controller.fatal(RuntimeError('injected'))
            writer.assert_not_called()

    def test_timer_to_paint(self):
        """A real timer paints injected time within the acceptance tolerance."""
        self.check_timer_phase(30)

    def test_timer_to_paint_mid_interval(self):
        """Check delivery when time advances midway through a timer interval."""
        self.check_timer_phase(125)

    def check_timer_phase(self, phase):
        """Measure one injected transition through the real event loop."""
        self.controller.start()
        self.controller.timer.stop()
        start = monotonic()
        boundary = start + phase / 1000

        def clock():
            """Advance a coherent wall-clock sample across the boundary."""
            remaining = boundary - monotonic()
            if remaining > 0:
                return TimeSample(ClockTime(11, 59), 59, max(0, 999-int(remaining*1000)))
            return TimeSample(ClockTime(12, 0), 0, min(999, int(-remaining*1000)))

        self.controller.time_provider = clock
        painted = []
        self.controller.window.painted.connect(lambda p: painted.append((monotonic(), decode(p))))
        self.controller.sample()
        while not any(t == (12, 0) for _, t in painted) and monotonic()-start < 1.5:
            QTest.qWait(5)
        arrival = next(stamp for stamp, t in painted if t == (12, 0))
        self.assertGreaterEqual(arrival, boundary)
        self.assertLessEqual(arrival-boundary, 0.5)

    def test_render_and_resize_interaction(self):
        """Sample every tile and exercise pointer-driven resizing."""
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtGui import QColor
        from fibonacci_clock.encoding import Colour
        from fibonacci_clock.window import PALETTE, TILES
        window=self.controller.window
        pattern=tuple(Colour(c) for c in (5,3,0,2,4,1))
        window.set_pattern(pattern)
        window.show()
        QTest.qWait(20)
        image=window.grab().toImage()
        dpr=image.devicePixelRatio()
        for (x,y,w,h),colour in zip(TILES,pattern):
            pixel=image.pixelColor(int((x+w/2)*window.width()*dpr),
                                   int((y+h/2)*window.height()*dpr))
            self.assertEqual(pixel,QColor(PALETTE[colour]))
        original=window.record()
        corner=QPoint(window.width()-2,window.height()-2)
        QTest.mousePress(window,Qt.MouseButton.LeftButton,pos=corner)
        QTest.mouseMove(window,corner+QPoint(65,40))
        QTest.mouseRelease(window,Qt.MouseButton.LeftButton,pos=corner+QPoint(65,40))
        self.assertEqual(window.record().width,original.width+65)
        self.assertEqual(window.record().height,original.height+40)
        self.assertEqual(window.record().x,original.x)
        self.assertIsNone(window._drag)

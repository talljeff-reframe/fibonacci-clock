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
from fibonacci_clock.controller import ClockController
from fibonacci_clock.encoding import ClockTime, decode
from fibonacci_clock.settings import Geometry, load, save
from fibonacci_clock.window import Screen, reconcile, resize_geometry, visible_move, hit_region

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)
SCREEN = Screen(0,0,1920,1080,True)


class GeometryTests(unittest.TestCase):
    def test_projection_and_anchors(self):
        """Check every drag direction and the opposing-axis regression."""
        g=Geometry(100,100,50)
        for region,dx,dy in [('rb',65,40),('lt',-65,-40),('rt',65,-40),('lb',-65,40),
                             ('l',-65,0),('r',65,0),('t',0,-40),('b',0,40)]:
            result=resize_geometry(g,region,dx,dy,SCREEN)
            self.assertEqual(result.scale,55)
            if 'l' in region: self.assertEqual(result.x+13*result.scale,g.x+650)
            if 't' in region: self.assertEqual(result.y+8*result.scale,g.y+400)
        for dy in (-39,-41):
            self.assertEqual(resize_geometry(g,'rb',65,dy,SCREEN).scale,52)
        self.assertEqual(hit_region(1,1,650,400),'lt')
        self.assertEqual(hit_region(300,200,650,400),'')

    def test_screen_reconciliation(self):
        """Restore offscreen and oversized windows, including small monitors."""
        self.assertEqual(reconcile(None,[SCREEN]),Geometry(635,340,50))
        small=Screen(-100,-100,130,80,True)
        self.assertEqual(reconcile(Geometry(999,999,500),[small]),Geometry(-100,-100,10))
        moved=visible_move(Geometry(5000,5000,50),[SCREEN])
        self.assertLessEqual(moved.x,1888)
        self.assertLessEqual(moved.y,1048)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        """Build a clock against temporary settings and mutable fake time."""
        self.temp=TemporaryDirectory()  # Isolated settings root.
        self.path=Path(self.temp.name)/'.fibonacci-clock'/'geometry.json'  # Test storage path.
        self.time=ClockTime(11,59)  # Mutable injected civil time.
        self.controller=ClockController(APP,lambda:self.time,self.path)  # Lifecycle under test.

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
        self.assertIsNotNone(load(self.path).geometry)

    def test_valid_startup_preserved_and_invalid_repaired(self):
        """Only missing or unusable records are replaced at startup."""
        for data in ('{"version":1,"x":-9999,"y":0,"scale":50}', '{broken'):
            self.path.write_text(data)
            other=ClockController(APP,lambda:self.time,self.path)
            if data.startswith('{"'):
                self.assertEqual(self.path.read_text(),data)
            else:
                self.assertIsNotNone(load(self.path).geometry)
            other.window.finish_close()
            APP.removeEventFilter(other)
            other.deleteLater()

    def test_write_failure_retry_and_fatal(self):
        """Failed initial saves are retried; fatal shutdown does not save."""
        self.path.unlink()
        with patch('fibonacci_clock.settings.save',return_value=False) as writer:
            other=ClockController(APP,lambda:self.time,self.path)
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
        QTest.qWait(phase)
        self.time=ClockTime(12,0)
        painted=[]
        self.controller.window.painted.connect(lambda p:painted.append((monotonic(),decode(p))))
        start=monotonic()
        while not any(t==(12,0) for _,t in painted) and monotonic()-start<1:
            QTest.qWait(10)
        arrival=next(stamp for stamp,t in painted if t==(12,0))
        self.assertLessEqual(arrival-start,0.5)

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
        scale=window.width()/13
        for (x,y,size),colour in zip(TILES,pattern):
            pixel=image.pixelColor(int((x+size/2)*scale*dpr),int((y+size/2)*scale*dpr))
            self.assertEqual(pixel,QColor(PALETTE[colour]))
        original=window.record()
        corner=QPoint(window.width()-2,window.height()-2)
        QTest.mousePress(window,Qt.MouseButton.LeftButton,pos=corner)
        QTest.mouseMove(window,corner+QPoint(65,40))
        QTest.mouseRelease(window,Qt.MouseButton.LeftButton,pos=corner+QPoint(65,40))
        self.assertEqual(window.record().scale,original.scale+5)
        self.assertEqual(window.record().x,original.x)
        self.assertIsNone(window._drag)

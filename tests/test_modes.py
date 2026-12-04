"""Mode policies, menu integration, and complete preference persistence."""

import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from fibonacci_clock import modes, settings
from fibonacci_clock.controller import ClockController, TimeSample
from fibonacci_clock.encoding import ClockTime, candidates, decode, select_pattern

APP = QApplication.instance() or QApplication([])
APP.setQuitOnLastWindowClosed(False)


class RecordingRandom(Random):
    def __init__(self):
        """Record choice inputs while deterministically returning the last option."""
        super().__init__(0)
        self.choices = []  # Candidate collections passed to the uniform-choice API.

    def choice(self, sequence):
        """Expose any filtering or weighting by recording the exact collection."""
        self.choices.append(sequence)
        return sequence[-1]


class PolicyTests(unittest.TestCase):
    def test_all_times(self):
        """Both policies produce valid times and Random sees every candidate."""
        rng = RecordingRandom()
        for hour in range(1, 13):
            for minute in range(60):
                time = ClockTime(hour, minute)
                previous = select_pattern(time)
                self.assertEqual(modes.select('easy_reading', time, previous, rng), previous)
                chosen = modes.select('random', time, previous, rng)
                self.assertIs(rng.choices[-1], candidates(time))
                self.assertEqual(chosen, candidates(time)[-1])
                self.assertEqual(decode(chosen), (hour, minute))
        self.assertEqual(len(rng.choices), 720)

    def test_random_can_repeat(self):
        """History does not filter Random's input or force a changed pattern."""
        rng = RecordingRandom()
        time = ClockTime(11, 24)
        first = modes.select('random', time, None, rng)
        self.assertEqual(modes.select('random', time, first, rng), first)


class ModeIntegrationTests(unittest.TestCase):
    def setUp(self):
        """Create a default-mode clock against isolated storage."""
        self.temp = TemporaryDirectory()  # Isolated settings root.
        self.path = Path(self.temp.name) / 'geometry.json'  # Test preferences.
        self.time = ClockTime(11, 24)  # Mutable local-time source.
        self.rng = RecordingRandom()  # Observable deterministic random source.
        self.controllers = []  # Controllers requiring Qt cleanup.
        self.controller = self.create_controller()  # Primary system under test.

    def create_controller(self):
        """Track a controller for reliable signal and widget cleanup."""
        controller = ClockController(APP, lambda: TimeSample(self.time, 0, 750), self.path, self.rng)
        self.controllers.append(controller)
        return controller

    def tearDown(self):
        """Release widgets and connections before deleting test settings."""
        for controller in self.controllers:
            controller.timer.stop()
            controller.window.finish_close()
            APP.removeEventFilter(controller)
            controller.window.deleteLater()
            controller.deleteLater()
        APP.sendPostedEvents()
        self.temp.cleanup()

    def test_switch_menu_save_and_restore(self):
        """Native actions select exactly one mode, persist it, and restore it."""
        c = self.controller
        self.assertEqual(c.mode, 'easy_reading')
        c.window.mode_actions['random'].trigger()
        self.assertEqual(c.mode, 'random')
        self.assertEqual(c.pattern, candidates(self.time)[-1])
        self.assertEqual(settings.load(self.path).settings.mode, 'random')
        self.assertEqual(sum(a.isChecked() for a in c.window.mode_actions.values()), 1)
        self.assertTrue(c.window.mode_actions['random'].isChecked())
        restored = self.create_controller()
        self.assertEqual(restored.mode, 'random')
        self.assertTrue(restored.window.mode_actions['random'].isChecked())
        previous = c.pattern
        c.window.mode_actions['easy_reading'].trigger()
        self.assertEqual(c.pattern, select_pattern(self.time, previous))
        self.assertEqual(settings.load(self.path).settings.mode, 'easy_reading')

    def test_submenu_mouse_selection(self):
        """Selecting the visible native submenu action updates mode and storage."""
        c = self.controller
        c.window.show()
        submenu = c.window.context_menu.actions()[0].menu()
        submenu.popup(c.window.pos())
        QTest.qWait(20)
        action = c.window.mode_actions['random']
        QTest.mouseClick(submenu, Qt.MouseButton.LeftButton,
                         pos=submenu.actionGeometry(action).center())
        self.assertEqual(c.mode, 'random')
        self.assertTrue(action.isChecked())
        self.assertEqual(settings.load(self.path).settings.mode, 'random')

    def test_no_rerandomization_and_boundary_switch(self):
        """Only changed minutes or modes request another random selection."""
        c = self.controller
        self.time = ClockTime(11, 25)
        c.change_mode('random')
        self.assertEqual(c.display_time, self.time)
        with patch('fibonacci_clock.settings.save') as writer:
            c.change_mode('random')
            c.sample()
            c._activation(Qt.ApplicationState.ApplicationActive)
            c.window.show()
            c.window.resize(401, 601)
            c.window.update()
            c.window.context_menu.popup(c.window.pos())
            QTest.qWait(20)
            c.window.context_menu.hide()
            writer.assert_not_called()
        self.assertEqual(len(self.rng.choices), 1)
        self.time = ClockTime(11, 26)
        c.sample()
        self.assertEqual(len(self.rng.choices), 2)
        self.assertEqual(decode(c.pattern), (11, 26))

    def test_failed_save_keeps_mode_and_retries(self):
        """Runtime preference survives failed storage and is retried on quit."""
        with patch('fibonacci_clock.settings.save', return_value=False) as writer:
            self.controller.change_mode('random')
            self.assertEqual(self.controller.mode, 'random')
            self.controller.shutdown()
            self.assertEqual(writer.call_count, 2)
            self.assertEqual(writer.call_args.args[1].mode, 'random')

    def test_missing_and_invalid_mode(self):
        """Missing mode preserves geometry; invalid mode replaces the whole record."""
        record = {'version': 2, 'x': 100, 'y': 100, 'width': 301, 'height': 501}
        self.path.write_text(json.dumps(record))
        loaded = settings.load(self.path)
        self.assertEqual(loaded.settings.mode, 'easy_reading')
        self.assertEqual(loaded.settings.geometry.width, 301)
        c = self.create_controller()
        self.assertEqual(c.window.record().width, 301)
        for invalid in ('unknown', None, 1, [], {}):
            self.path.write_text(json.dumps({**record, 'mode': invalid}))
            c = self.create_controller()
            self.assertEqual(c.mode, 'easy_reading')
            self.assertEqual(settings.load(self.path).settings.mode, 'easy_reading')
            self.assertEqual(c.window.record().width, 650)

    def test_registry_extension(self):
        """A new registered selector appears and dispatches without branching."""
        calls = []

        def selector(time, previous, rng):
            """Record dispatch and return a valid deterministic candidate."""
            calls.append((time, previous, rng))
            return candidates(time)[0]

        with patch.object(modes, 'MODES', {**modes.MODES, 'test_mode': modes.ClockMode('Test Mode', selector)}):
            c = self.create_controller()
            c.window.mode_actions['test_mode'].trigger()
            self.assertEqual(c.mode, 'test_mode')
            self.assertEqual(len(calls), 1)
            self.assertEqual(settings.load(self.path).settings.mode, 'test_mode')
            self.assertTrue(c.window.mode_actions['test_mode'].isChecked())

    def test_pretty_menu_persistence_and_seconds(self):
        """Pretty uses the native menu, restores, and selects only on minute changes."""
        c = self.controller
        self.assertEqual(list(c.window.mode_actions), ['easy_reading', 'random', 'pretty'])
        c.window.show()
        submenu = c.window.context_menu.actions()[0].menu()
        submenu.popup(c.window.pos())
        QTest.qWait(20)
        action = c.window.mode_actions['pretty']
        QTest.mouseClick(submenu, Qt.MouseButton.LeftButton,
                         pos=submenu.actionGeometry(action).center())
        self.assertEqual(c.mode, 'pretty')
        self.assertTrue(action.isChecked())
        self.assertEqual(sum(a.isChecked() for a in c.window.mode_actions.values()), 1)
        self.assertEqual(settings.load(self.path).settings.mode, 'pretty')
        self.assertEqual(decode(c.pattern), (11, 24))
        restored = self.create_controller()
        self.assertEqual(restored.mode, 'pretty')
        self.assertTrue(restored.window.mode_actions['pretty'].isChecked())
        c.change_seconds_display('right')
        c.change_digital_time(True)
        original = c.pattern
        self.rng.choices.clear()
        c.time_provider = lambda: TimeSample(self.time, 37, 750)
        c.sample()
        c.change_mode('pretty')
        c._activation(Qt.ApplicationState.ApplicationActive)
        c.window.resize(401, 601)
        c.window.repaint()
        self.assertEqual(self.rng.choices, [])
        self.assertIs(c.pattern, original)
        self.assertEqual(c.window.second, 37)
        self.time = ClockTime(11, 25)
        c.sample()
        self.assertEqual(len(self.rng.choices), 1)
        self.assertEqual(decode(c.pattern), (11, 25))

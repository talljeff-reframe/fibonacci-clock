"""Bounded subprocess checks for the installed launcher and shutdown paths."""

import os
from pathlib import Path
import subprocess
import sys
import unittest


class LaunchTests(unittest.TestCase):
    def test_help_and_errors(self):
        """Both entry points expose the same argument contract without a GUI."""
        for command in ([str(Path(sys.executable).parent/'fibonacci-clock')],
                        [sys.executable,'-m','fibonacci_clock']):
            for args,code in [(['--help'],0),(['--invalid'],2)]:
                result=subprocess.run(command+args,capture_output=True,text=True,timeout=3)
                self.assertEqual(result.returncode,code,result.stderr)

    def test_sigint(self):
        """SIGINT reaches orderly shutdown and saves isolated geometry."""
        self.run_scenario('signal.raise_signal(signal.SIGINT)',0)

    def test_close(self):
        """Ordinary window closure reaches the controller's quit path."""
        self.run_scenario('next(w for w in QApplication.topLevelWidgets() if isinstance(w, ClockWindow)).close()',0)

    def test_fatal_callback(self):
        """An exception in a Qt callback exits nonzero rather than going stale."""
        self.run_scenario('raise RuntimeError("injected callback failure")',1)

    def run_scenario(self, action, code):
        """Run the real launcher with injected path and a bounded callback."""
        script='''
from pathlib import Path
from tempfile import TemporaryDirectory
import signal
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from fibonacci_clock import settings
from fibonacci_clock.__main__ import main
from fibonacci_clock.window import ClockWindow
with TemporaryDirectory() as directory:
    path=Path(directory)/'.fibonacci-clock'/'geometry.json'
    settings.default_path=lambda:path
    def trigger():
        ACTION
    original=QApplication.exec
    def execute(app):
        QTimer.singleShot(100,trigger)
        QTimer.singleShot(1500,lambda:app.exit(9))
        return original()
    QApplication.exec=execute
    result=main()
    assert path.exists()
    raise SystemExit(result)
'''.replace('ACTION',action)
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen')
        result=subprocess.run([sys.executable,'-c',script],env=env,capture_output=True,text=True,timeout=4)
        self.assertEqual(result.returncode,code,result.stderr)
        if code == 1:
            self.assertIn('injected callback failure',result.stderr)

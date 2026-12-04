"""Bundled diagnostics and shared packaging entry contract."""

import ast
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch
from fibonacci_clock import diagnostics


class PackagingTests(unittest.TestCase):
    def test_bounded_logging(self):
        """Bundled stderr writes to isolated rotating storage."""
        with TemporaryDirectory() as directory, patch('pathlib.Path.home', return_value=Path(directory)), \
                patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'stderr'):
            diagnostics.configure()
            stream = sys.stderr
            stream.write('test diagnostic\n')
            stream.flush()
            self.assertIn('test diagnostic', (Path(directory)/'.fibonacci-clock/app.log').read_text())
            handler = stream.logger.handlers[0]
            self.assertEqual(handler.maxBytes, 262144)
            self.assertEqual(handler.backupCount, 2)
            handler.close()

    def test_unwritable_logging(self):
        """An unwritable log directory leaves diagnostics nonfatal."""
        with patch.object(sys, 'frozen', True, create=True), \
                patch('pathlib.Path.mkdir', side_effect=PermissionError):
            before = sys.stderr
            diagnostics.configure()
            self.assertIs(sys.stderr, before)

    def test_fatal_dialog(self):
        """Bundled errors request a visible dialog; source launches do not."""
        with patch('PySide6.QtWidgets.QApplication.instance', return_value=object()), \
                patch('PySide6.QtWidgets.QMessageBox.critical') as dialog:
            with patch.object(sys, 'frozen', True, create=True):
                diagnostics.show_fatal(RuntimeError('test failure'))
            self.assertIn('test failure', dialog.call_args.args[2])
            dialog.reset_mock()
            with patch.object(sys, 'frozen', False, create=True):
                diagnostics.show_fatal(RuntimeError('test failure'))
            dialog.assert_not_called()

    def test_packaging_entry(self):
        """The frozen entry imports the same main function as the console launcher."""
        tree = ast.parse(Path('scripts/app_entry.py').read_text())
        imports = [n for n in tree.body if isinstance(n, ast.ImportFrom)]
        self.assertEqual(imports[0].module, 'fibonacci_clock.__main__')
        self.assertEqual(imports[0].names[0].name, 'main')

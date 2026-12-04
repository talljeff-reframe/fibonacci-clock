"""Storage recovery and replacement in isolated directories."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
from fibonacci_clock.settings import Geometry, AppSettings, LoadStatus, load, save


class SettingsTests(unittest.TestCase):
    def test_creation_invalid_records_and_replacement(self):
        """Repair invalid records and create missing parent directories."""
        with TemporaryDirectory() as directory:
            path = Path(directory)/'.fibonacci-clock'/'geometry.json'
            self.assertEqual(load(path).status,LoadStatus.MISSING)
            geometry = Geometry(-100,40,301,701)
            self.assertTrue(save(path,AppSettings(geometry)))
            self.assertEqual(load(path).settings.geometry,geometry)
            for data in (b'\xff', b'{', b'[]', b'{}',
                         b'{"version":1,"x":0,"y":0,"scale":50}',
                         b'{"version":2,"x":true,"y":0,"width":650,"height":400}',
                         b'{"version":2,"x":0,"y":0,"width":0,"height":400}',
                         b'{"version":2,"x":0,"y":0,"width":650,"height":-1}',
                         b'{"version":2,"x":0,"y":0,"width":650,"height":1.5}'):
                path.write_bytes(data)
                self.assertEqual(load(path).status,LoadStatus.UNUSABLE)
                self.assertTrue(save(path,AppSettings(geometry)))
                self.assertEqual(load(path).settings.geometry,geometry)

    def test_failures_preserve_old_file(self):
        """Atomic replacement failure preserves old bytes and removes temp files."""
        with TemporaryDirectory() as directory:
            path=Path(directory)/'geometry.json'
            save(path,AppSettings(Geometry(0,0,650,400)))
            old=path.read_bytes()
            with patch('fibonacci_clock.settings.os.replace',side_effect=PermissionError('denied')):
                self.assertFalse(save(path,AppSettings(Geometry(1,2,260,160))))
            self.assertEqual(path.read_bytes(),old)
            self.assertEqual(list(path.parent.iterdir()),[path])
            with patch('pathlib.Path.read_text',side_effect=PermissionError('denied')):
                self.assertEqual(load(path).status,LoadStatus.UNUSABLE)

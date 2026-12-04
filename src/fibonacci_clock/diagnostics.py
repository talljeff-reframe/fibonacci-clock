"""Bounded diagnostics for Finder-launched application bundles."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys


class DiagnosticStream:
    def __init__(self, logger):  # Dedicated bundled-process diagnostic logger.
        """Adapt stderr writes to the rotating log without terminal dependencies."""
        self.logger = logger  # Destination for nonempty diagnostic messages.

    def write(self, message):
        """Record diagnostics emitted by existing application error paths."""
        if message.strip():
            self.logger.error(message.rstrip())
        return len(message)

    def flush(self):
        """Flush handlers when callers flush stderr."""
        for handler in self.logger.handlers:
            handler.flush()


def configure():
    """Route bundled diagnostics to a bounded log; tolerate unwritable storage."""
    if not getattr(sys, 'frozen', False):
        return
    try:
        path = Path.home() / '.fibonacci-clock' / 'app.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=262144, backupCount=2)
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        logger = logging.getLogger('fibonacci_clock.bundle')
        logger.handlers = [handler]
        logger.propagate = False
        logger.setLevel(logging.ERROR)
        sys.stderr = DiagnosticStream(logger)
    except OSError:
        pass  # Failure to log must not prevent launch or obscure the error dialog.


def show_fatal(error):
    """Report bundled fatal errors visibly while source launches retain stderr."""
    if getattr(sys, 'frozen', False):
        from PySide6.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is not None:
            QMessageBox.critical(None, 'Fibonacci Clock',
                                 f'Fibonacci Clock could not continue.\n\n{error}')

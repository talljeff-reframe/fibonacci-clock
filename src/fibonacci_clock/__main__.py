"""Shared console and module entry point."""

import argparse
import signal
import sys


def main() -> int:
    """Validate arguments, initialize Qt, and run the clock lifecycle."""
    from . import diagnostics
    diagnostics.configure()
    parser = argparse.ArgumentParser(prog='fibonacci-clock', description='Display a Fibonacci clock on the desktop.')
    parser.parse_args()
    from PySide6.QtWidgets import QApplication
    from .controller import ClockController

    app = QApplication([])
    app.setApplicationName('Fibonacci Clock')
    app.setQuitOnLastWindowClosed(False)
    controller = None
    old_hook = sys.excepthook
    old_signal = signal.getsignal(signal.SIGINT)

    def exception_hook(kind, error, traceback):
        """Catch exceptions escaping Python callbacks invoked by Qt."""
        if controller is not None:
            controller.fatal(error)
        else:
            print(f'Fibonacci Clock failed: {error}', file=sys.stderr)
            diagnostics.show_fatal(error)
            app.exit(1)

    try:
        sys.excepthook = exception_hook
        controller = ClockController(app)
        signal.signal(signal.SIGINT, lambda *_: controller.shutdown())
        controller.start()
        return app.exec()
    except Exception as error:
        if controller is not None:
            controller.fatal(error)
        else:
            print(f'Fibonacci Clock failed: {error}', file=sys.stderr)
            diagnostics.show_fatal(error)
        return 1
    finally:
        sys.excepthook = old_hook
        signal.signal(signal.SIGINT, old_signal)


if __name__ == '__main__':
    raise SystemExit(main())

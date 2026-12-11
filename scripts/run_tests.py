"""Same unittest discovery, with a hard, non-successful timeout per test.

The Qt guards close unexpected dialogs in the affected suites. This independent
fallback also detects a blocked native loop, worker, or teardown. On timeout
faulthandler prints all Python thread stacks then exits nonzero (no packaging).
"""
import faulthandler
import unittest
import sys
import traceback
from contextlib import contextmanager
from unittest.mock import patch

TEST_TIMEOUT_SECONDS = 120


class WatchdogResult(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.stream.flush()
        faulthandler.dump_traceback_later(TEST_TIMEOUT_SECONDS, exit=True)

    def stopTest(self, test):
        faulthandler.cancel_dump_traceback_later()
        super().stopTest(test)


@contextmanager
def trace_error_dialogs():
    """Log real application warning/critical dialogs before entering Qt.exec().

    This is observation only: the existing intentional interactions and local
    modal guards keep their behavior. The hard watchdog is the fallback.
    """
    try:
        from app.dialogs import QMessageBox
    except ModuleNotFoundError as exc:
        if exc.name != 'PySide6':
            raise
        # Discovery already reports the missing Qt modules as failures.
        yield
        return
    original = QMessageBox._localized

    def traced(cls, parent, title, text, icon, buttons, default):
        if icon in (cls.Icon.Warning, cls.Icon.Critical):
            print(f'\n[Qt {icon.name}] {title}: {text}', file=sys.stderr, flush=True)
            if sys.exc_info()[0] is not None:
                traceback.print_exc(file=sys.stderr)
                sys.stderr.flush()
        return original(parent, title, text, icon, buttons, default)

    with patch.object(QMessageBox, '_localized', classmethod(traced)):
        yield


def main():
    suite = unittest.defaultTestLoader.discover('tests', pattern='test_*.py')
    try:
        with trace_error_dialogs():
            result = unittest.TextTestRunner(verbosity=2, resultclass=WatchdogResult).run(suite)
    finally:
        faulthandler.cancel_dump_traceback_later()
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())

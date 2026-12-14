"""Same unittest discovery, with a hard, non-successful timeout per test.

The Qt guards close unexpected dialogs in the affected suites. This independent
fallback also detects a blocked native loop, worker, or teardown. On timeout
faulthandler prints all Python thread stacks then exits nonzero (no packaging).
"""
import faulthandler
import unittest
import sys
import traceback
import threading
from pathlib import Path
from contextlib import contextmanager
from unittest.mock import patch

TEST_TIMEOUT_SECONDS = 120


class WatchdogResult(unittest.TextTestResult):
    def startTest(self, test):
        super().startTest(test)
        self.stream.flush()
        faulthandler.dump_traceback_later(TEST_TIMEOUT_SECONDS, exit=True)
        self._focus_trace = None
        test_id = test.id()
        if ('test_block10_fix02_ui.' in test_id or 'test_unit_selection_ui.' in test_id or
                test_id.endswith('test_keyboard_entry_tab_add_and_save_active_cell') or
                test_id.endswith('test_fix02_unit_popup_survives_remote_recipe') or
                test_id.endswith('test_fix02_mobile_review_custom_unit_commits_original') or
                'test_fix02_selection_window_click_' in test_id):
            live='test_fix02_selection_window_click_' in test_id
            if live: print(f'[IMPORT launcher] inicio traza {test_id}',file=sys.stderr,flush=True)
            from scripts.qt_focus_trace import FocusTrace
            self._focus_trace = FocusTrace(live=live)
            if live: print('[IMPORT launcher] traza instalada',file=sys.stderr,flush=True)

    def _report_focus(self, test):
        if getattr(self, '_focus_trace', None) is not None:
            try:
                self.stream.write(self._focus_trace.failure_report(test))
                self.stream.flush()
            except Exception:
                traceback.print_exc(file=sys.stderr)

    def addFailure(self, test, err):
        self._report_focus(test)
        super().addFailure(test, err)

    def addError(self, test, err):
        self._report_focus(test)
        super().addError(test, err)

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self._report_focus(test)
        super().addSubTest(test, subtest, err)

    def stopTest(self, test):
        try:
            if self._focus_trace is not None:
                self._focus_trace.close()
                self._focus_trace = None
        finally:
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


def duplicate_test_modules(root=Path('.')):
    """Detect import-name collisions before unittest imports anything."""
    locations = {}
    for path in sorted([*root.glob('test_*.py'), *(root / 'tests').rglob('test_*.py')]):
        locations.setdefault(path.stem.casefold(), []).append(path)
    return {name: paths for name, paths in locations.items() if len(paths) > 1}


@contextmanager
def uncaught_diagnostics():
    """Record uncaught Python/Qt callback exceptions without accepting them."""
    failures=[]
    old_sys=sys.excepthook
    old_thread=threading.excepthook
    def hook(kind,value,tb):
        failures.append(kind.__name__)
        print('[Excepción no capturada]',file=sys.stderr,flush=True)
        old_sys(kind,value,tb)
        sys.stderr.flush()
    def thread_hook(args):
        failures.append(args.exc_type.__name__)
        print('[Excepción no capturada en hilo]',file=sys.stderr,flush=True)
        old_thread(args)
        sys.stderr.flush()
    sys.excepthook=hook
    threading.excepthook=thread_hook
    restore_qt=None
    try:
        try:
            from PySide6.QtCore import qInstallMessageHandler
        except ModuleNotFoundError as exc:
            if exc.name!='PySide6': raise
        else:
            counts={}
            def qt_message(kind,context,message):
                # No QObject access here; Qt may be reporting a fatal error.
                key=(kind,message)
                counts[key]=counts.get(key,0)+1
                if counts[key]<=3 or kind.name=='QtFatalMsg':
                    print(f'[Qt {kind.name}] {message}',file=sys.stderr,flush=True)
            previous=qInstallMessageHandler(qt_message)
            restore_qt=lambda: qInstallMessageHandler(previous)
        yield failures
    finally:
        if restore_qt is not None: restore_qt()
        sys.excepthook=old_sys
        threading.excepthook=old_thread


def main():
    faulthandler.enable(all_threads=True)
    with uncaught_diagnostics() as uncaught:
        status=run_suite()
    if uncaught:
        print(f'Excepciones no capturadas: {uncaught}',file=sys.stderr,flush=True)
        return 1
    return status


def run_suite():
    duplicates = duplicate_test_modules()
    if duplicates:
        print('Módulos de pruebas duplicados; corrige sus rutas antes de compilar:', file=sys.stderr)
        for name, paths in duplicates.items():
            print(f'  {name}: ' + ', '.join(str(path) for path in paths), file=sys.stderr)
        return 1
    names = sys.argv[1:]
    if names:
        sys.path.insert(0, str(Path('tests').resolve()))
        suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    else:
        suite = unittest.defaultTestLoader.discover('tests', pattern='test_*.py')
    try:
        with trace_error_dialogs():
            result = unittest.TextTestRunner(verbosity=2, resultclass=WatchdogResult).run(suite)
    finally:
        faulthandler.cancel_dump_traceback_later()
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())

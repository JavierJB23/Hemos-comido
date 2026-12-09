"""Thread-safe, non-personal diagnostics for long-period generation."""
from threading import Lock
from time import monotonic


class GenerationProgress:
    def __init__(self, period_type):
        self._lock = Lock()
        self._started = monotonic()
        self._data = {"period": period_type, "phase": "submitted", "commit": "not_started"}
        self._history = []

    def report(self, phase, **details):
        with self._lock:
            elapsed = round(monotonic() - self._started, 4)
            self._data.update(phase=phase, **details)
            self._history.append((phase, elapsed))

    def snapshot(self):
        with self._lock:
            return {**self._data, "elapsed_s": round(monotonic() - self._started, 4),
                    "phases": tuple(self._history)}

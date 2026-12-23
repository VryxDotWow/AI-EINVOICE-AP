"""Windows-safe deletion helpers with deferred cleanup for persistent file locks."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

_RETRY_DELAYS = (0.15, 0.3, 0.6, 1.0, 1.5, 2.0, 2.0, 2.0, 2.0)
_deferred_lock = threading.Lock()
_deferred_paths: set[str] = set()


def _retry_file_operation(path: Path, operation, description: str):
    last_error = None
    for attempt, delay in enumerate(_RETRY_DELAYS, start=1):
        try:
            return operation()
        except OSError as exc:
            last_error = exc
            winerror = getattr(exc, "winerror", None)
            if winerror not in (5, 32, 33) and getattr(exc, "errno", None) not in (13, 16, 26):
                raise
            if attempt < len(_RETRY_DELAYS):
                time.sleep(delay)
    raise PermissionError(
        f"Windows is still using or locking '{path.name}'. "
        f"Last error during {description}: {last_error}"
    ) from last_error


def schedule_deferred_delete(path: Path) -> None:
    """Retry a previously validated file path in the background after DB commit."""
    target = str(Path(path).resolve())
    with _deferred_lock:
        if target in _deferred_paths:
            return
        _deferred_paths.add(target)

    def worker():
        try:
            # Retry for up to 10 minutes. A preview/Excel handle commonly closes
            # when the response or user action finishes.
            for _ in range(120):
                try:
                    candidate = Path(target)
                    if not candidate.exists():
                        return
                    candidate.unlink()
                    return
                except OSError:
                    time.sleep(5)
        finally:
            with _deferred_lock:
                _deferred_paths.discard(target)

    threading.Thread(target=worker, name="vryx-deferred-file-delete", daemon=True).start()


def stage_file_for_delete(original: Path, quarantine: Path) -> bool:
    """Atomically quarantine an approved file; return False if Windows keeps it locked."""
    original = Path(original)
    quarantine = Path(quarantine)
    try:
        if quarantine.exists():
            _retry_file_operation(quarantine, lambda: quarantine.unlink(), "removing an old delete marker")
        _retry_file_operation(original, lambda: os.replace(original, quarantine), "staging the file for deletion")
        return True
    except PermissionError:
        # Do not fail the whole invoice deletion because a generated CSV is open.
        # Caller schedules this exact, already-validated path after DB commit.
        return False


def permanently_delete_file(path: Path) -> None:
    path = Path(path)
    if path.exists():
        _retry_file_operation(path, lambda: path.unlink(missing_ok=True), "permanently deleting the file")


def restore_staged_file(original: Path, quarantine: Path) -> None:
    original = Path(original)
    quarantine = Path(quarantine)
    if quarantine.exists() and not original.exists():
        _retry_file_operation(quarantine, lambda: os.replace(quarantine, original), "restoring a file after deletion rollback")

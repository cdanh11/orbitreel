"""Cross-platform inter-process file locking."""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO


class LockAcquisitionError(RuntimeError):
    """Raised when a non-blocking FileLock cannot be acquired."""


class FileLock:
    """Cross-platform inter-process file lock using msvcrt (Windows) or fcntl (POSIX)."""

    def __init__(self, path: Path | str, blocking: bool = True) -> None:
        self.path = Path(path)
        self.blocking = blocking
        self._fh: IO[bytes] | None = None
        self.acquired: bool = False

    def acquire(self) -> bool:
        """Acquire the file lock. Raises LockAcquisitionError if blocking=False and held."""
        if self.acquired:
            return True

        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                mode = msvcrt.LK_LOCK if self.blocking else msvcrt.LK_NBLCK
                msvcrt.locking(fh.fileno(), mode, 1)
            else:
                import fcntl

                flags = fcntl.LOCK_EX if self.blocking else (fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh.fileno(), flags)
        except OSError as exc:
            fh.close()
            self._fh = None
            self.acquired = False
            if not self.blocking:
                raise LockAcquisitionError(f"Could not acquire lock on {self.path}") from exc
            raise

        self._fh = fh
        self.acquired = True
        return True

    def try_acquire(self) -> bool:
        """Attempt non-blocking acquisition, returning True on success and False if held."""
        prev_blocking = self.blocking
        self.blocking = False
        try:
            return self.acquire()
        except LockAcquisitionError:
            return False
        finally:
            self.blocking = prev_blocking

    def release(self) -> None:
        """Release the file lock and close the underlying handle."""
        if self._fh is None:
            self.acquired = False
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                self._fh.close()
            finally:
                self._fh = None
                self.acquired = False

    def __enter__(self) -> FileLock:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()

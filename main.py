"""Wordpocket application entry point.

Both ``python main.py`` and the packaged Windows executable start here.
"""

from __future__ import annotations

import os
import sys
import tempfile

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from core import APP_NAME, APP_VERSION, ORG_NAME
from main_window import DictionaryApp


def _acquire_single_instance_lock() -> QLockFile | None:
    """Ensure only one Wordpocket instance runs at a time.

    Returns the held :class:`QLockFile` (keep a reference so it is not
    garbage-collected) or ``None`` when another instance is already running.
    """
    lock_path = os.path.join(tempfile.gettempdir(), f"{APP_NAME.lower()}.lock")
    lock = QLockFile(lock_path)
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        return None
    return lock


def main() -> int:
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationDisplayName(APP_NAME)
    QApplication.setApplicationVersion(APP_VERSION)
    QApplication.setOrganizationName(ORG_NAME)

    app = QApplication(sys.argv)
    # Closing the main window only hides it to the tray; quitting is explicit.
    app.setQuitOnLastWindowClosed(False)

    lock = _acquire_single_instance_lock()
    if lock is None:
        QMessageBox.information(None, APP_NAME, "Wordpocket zaten çalışıyor.")
        return 0

    window = DictionaryApp()
    window.show()

    exit_code = app.exec()
    lock.unlock()
    return exit_code


if __name__ == "__main__":
    sys.exit(main())

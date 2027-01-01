"""
CellPolariS — robust cross-platform folder/file opener  (v0.1.4)
══════════════════════════════════════════════════════════════════

Why this module exists
──────────────────────
Coauthor testing of v0.1.3 reported that "Open Output Folder" type
buttons silently failed when the path was on a Windows network share
(mapped Z: drive, OneDrive folder, UNC ``\\\\server\\share\\…``).  The
underlying problem is that the three native APIs we had been using
do not behave identically on Windows network paths:

  * ``QDesktopServices.openUrl(QUrl.fromLocalFile(path))``
        Returns False (no popup, no log) when Qt cannot resolve the
        URL through ShellExecuteEx for a network path under certain
        elevation / security contexts.

  * ``os.startfile(path)``
        Can raise OSError with a vague WinError when the path's
        file association cannot be resolved on a network share, or
        when the process and the user's interactive Explorer session
        have different drive-mapping views.

  * ``subprocess.Popen(["explorer.exe", path])``
        Runs in the user's interactive session and almost always
        succeeds on paths the user can navigate to in Explorer,
        because the mapped drives are visible to that process.
        This is the most reliable fallback for Windows.

Strategy
────────
``open_in_file_manager(path)`` tries each method in order from
"cleanest" to "most likely to work on edge cases":

  1.  QDesktopServices.openUrl — succeeds on every local path on
      every OS; cheapest if it works.
  2.  os.startfile (Windows only) — often succeeds when (1) fails
      for non-folder targets (file association).
  3.  subprocess.Popen(["explorer.exe", normalized_path])
      (Windows only) — the most reliable on mapped/UNC drives.
  4.  Clipboard fallback — copy the path to the clipboard and
      surface a QMessageBox so the user can paste it into the
      Explorer address bar.  Never silent.

For non-Windows platforms only methods (1) and (4) apply, since
``open`` (macOS) and ``xdg-open`` (Linux) are essentially equivalent
to (1) and we have not seen them fail on network mounts.

Return value
────────────
Returns True on success of any of methods 1–3, False if the user
was shown the clipboard fallback (path was still made available).
None on the rare case where the path is empty or not a string —
callers can treat that as a no-op.
"""

from __future__ import annotations

import os
import sys
from typing import Optional

# These imports are kept local to keep this module importable in test
# contexts where PyQt6 might not be installed.  At runtime in the
# packaged application PyQt6 is always present.
try:
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices, QGuiApplication
    from PyQt6.QtWidgets import QMessageBox
    _HAS_QT = True
except Exception:                                                    # pragma: no cover
    _HAS_QT = False


def _normalize_for_explorer(path: str) -> str:
    """Normalise a path for Windows Explorer.

    Explorer.exe is finicky about trailing slashes and forward
    slashes.  ``os.path.normpath`` converts forward slashes and
    collapses ``..``; we additionally strip any trailing separator
    so ``Z:\\foo\\`` becomes ``Z:\\foo`` (Explorer interprets the
    trailing slash as "show parent" in some Windows builds).
    """
    if not path:
        return path
    p = os.path.normpath(path)
    # Don't strip trailing sep from a bare drive letter ('Z:\').
    if len(p) > 3 and p.endswith(os.sep):
        p = p.rstrip(os.sep)
    return p


def _try_qdesktopservices(path: str) -> bool:
    if not _HAS_QT:
        return False
    try:
        return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
    except Exception:
        return False


def _try_os_startfile(path: str) -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        os.startfile(path)                                            # type: ignore[attr-defined]
        return True
    except Exception:
        return False


def _try_explorer_subprocess(path: str) -> bool:
    """Windows: launch explorer.exe in the user's interactive session.

    This is the most reliable method for mapped network drives — the
    explorer.exe child process inherits the user's drive mappings
    even when our parent process cannot resolve them through
    Qt / ShellExecute.
    """
    if not sys.platform.startswith("win"):
        return False
    import subprocess
    try:
        # Note: explorer.exe returns a non-zero exit code (1) on
        # success in some Windows versions — we ignore the return
        # code and rely on the exception to indicate true failure.
        subprocess.Popen(["explorer.exe", _normalize_for_explorer(path)])
        return True
    except Exception:
        return False


def _clipboard_and_warn(path: str, parent=None, label: str = "folder") -> bool:
    """Final fallback: copy ``path`` to the clipboard and surface a
    user-visible QMessageBox so the user can paste it into Explorer.
    Returns False (the path was *not* opened) but the user is
    informed and given a usable recovery action.
    """
    if not _HAS_QT:
        return False
    try:
        clip = QGuiApplication.clipboard()
        if clip is not None:
            clip.setText(path)
    except Exception:
        pass
    try:
        QMessageBox.warning(
            parent, f"Could not open {label}",
            f"CellPolariS was unable to open this {label} automatically:\n\n"
            f"{path}\n\n"
            f"This sometimes happens with paths on mapped network drives "
            f"(Z:, OneDrive, UNC shares) under certain Windows security "
            f"settings.  The path has been copied to your clipboard — "
            f"you can paste it into the Windows Explorer address bar "
            f"to navigate there manually."
        )
    except Exception:
        pass
    return False


def open_in_file_manager(path: str, parent=None) -> Optional[bool]:
    """Open ``path`` in the OS file manager, with robust Windows
    fallback for mapped/network drives and a visible failure mode.

    Parameters
    ----------
    path : str
        Filesystem path to a folder (preferred) or file.  If a file
        is passed, the OS file manager will typically open the
        containing folder with the file selected.
    parent : QWidget or None
        Parent widget for any QMessageBox shown in the clipboard
        fallback.  Optional.

    Returns
    -------
    True
        Path opened successfully via one of the native methods.
    False
        Path could not be opened; the user was shown a QMessageBox
        and the path was copied to the clipboard.  Never silent.
    None
        ``path`` was empty / not a string.  No-op.
    """
    if not isinstance(path, str) or not path.strip():
        return None
    path = path.strip()

    # If a file was passed, prefer to open its parent folder so users
    # get folder context (matches the existing UX in panel_status_card).
    target = path
    if os.path.isfile(target):
        parent_dir = os.path.dirname(target)
        if parent_dir and os.path.isdir(parent_dir):
            target = parent_dir

    # Method 1 — Qt cross-platform
    if _try_qdesktopservices(target):
        return True

    # Method 2 — Windows file association
    if _try_os_startfile(target):
        return True

    # Method 3 — Windows interactive-session explorer.exe (most
    # reliable for mapped/UNC paths)
    if _try_explorer_subprocess(target):
        return True

    # Method 4 — non-silent clipboard fallback
    return _clipboard_and_warn(target, parent=parent,
                               label="folder" if os.path.isdir(target) else "location")


def open_file_in_default_app(path: str, parent=None) -> Optional[bool]:
    """Open ``path`` (a file) in its default application — typically
    Excel for .csv/.xlsx, default image viewer for .png/.tif, etc.

    Uses os.startfile on Windows (which dispatches by file
    association), 'open' on macOS, 'xdg-open' on Linux.  Falls back
    to QDesktopServices, then to clipboard+warning.
    """
    if not isinstance(path, str) or not path.strip():
        return None
    path = path.strip()

    # On Windows, os.startfile uses the file association which is
    # what the user typically wants for a file (Excel for .csv etc).
    if _try_os_startfile(path):
        return True

    # Non-Windows: use Qt's openUrl
    if _try_qdesktopservices(path):
        return True

    # Linux / macOS subprocess fallbacks
    if sys.platform == "darwin":
        import subprocess
        try:
            subprocess.Popen(["open", path])
            return True
        except Exception:
            pass
    elif not sys.platform.startswith("win"):
        import subprocess
        try:
            subprocess.Popen(["xdg-open", path])
            return True
        except Exception:
            pass

    return _clipboard_and_warn(path, parent=parent, label="file")

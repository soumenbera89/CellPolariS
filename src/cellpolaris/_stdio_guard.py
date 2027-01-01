# pyi_rth_stdio_guard.py
# ---------------------------------------------------------------------------
# CellPolariS runtime hook — runs BEFORE any third-party code is imported.
#
# When PyInstaller builds with `console=False` (windowed mode), Windows'
# runw.exe bootloader sets `sys.stdout` and `sys.stderr` to None, not to
# discardable file-like objects.  Many libraries call print(...) during
# initialisation — notably Cellpose, StarDist, csbdeep, TensorFlow, and
# parts of PyTorch — and these calls then fail with
#
#     AttributeError: 'NoneType' object has no attribute 'write'
#
# The failure is INVISIBLE when the .exe is launched from PowerShell or
# cmd.exe (Windows attaches a console to the child process, so sys.stdout
# is valid) but appears on coauthors' machines who double-click the .exe
# from File Explorer.  This hook restores both streams to safe sinks
# before any of those libraries get to run.
#
# Behaviour:
#   • If CELLPOLARIS_LOG environment variable is set, both streams are
#     redirected to that file path (handy for field debugging — ask a
#     coauthor to set it, reproduce the bug, and email you the log).
#   • Otherwise both streams discard silently.
#
# The Qt error dialogs and the in-app SESSION CONSOLE widget use their
# own channels and are not affected by this hook.
# ---------------------------------------------------------------------------

import io
import os
import sys


class _NullWriter(io.TextIOBase):
    """Drop-in replacement for stdout/stderr that silently swallows output.

    Implements just enough of the file-like interface to satisfy print(),
    sys.stdout.write(), logging handlers, tqdm progress bars, TF/Torch
    banners, and the various other things that need a writable stream.
    """

    def write(self, s):
        # Return the byte / character count callers expect; never raise.
        try:
            return len(s)
        except TypeError:
            return 0

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def flush(self):
        pass

    def isatty(self):
        return False

    def writable(self):
        return True

    def readable(self):
        return False

    def seekable(self):
        return False


def _install():
    log_path = os.environ.get("CELLPOLARIS_LOG", "").strip()
    log_file = None

    # Optional file redirect — opens lazily so a bad path doesn't crash launch.
    if log_path:
        try:
            log_file = open(
                log_path,
                "a",
                buffering=1,           # line-buffered for live tailing
                encoding="utf-8",
                errors="replace",
            )
        except Exception:
            log_file = None

    if sys.stdout is None:
        sys.stdout = log_file if log_file is not None else _NullWriter()
    if sys.stderr is None:
        sys.stderr = log_file if log_file is not None else _NullWriter()

    # Some libs (e.g. tqdm) sniff sys.__stdout__ rather than sys.stdout.
    if getattr(sys, "__stdout__", None) is None:
        sys.__stdout__ = sys.stdout
    if getattr(sys, "__stderr__", None) is None:
        sys.__stderr__ = sys.stderr


# Run immediately on import — PyInstaller imports this file before user code.
try:
    _install()
except Exception:
    # Never let the hook itself break startup.  If something goes wrong
    # here the app may still print-crash later, but at least it'll launch.
    pass

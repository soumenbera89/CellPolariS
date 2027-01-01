"""
recent_analyses.py
==================

Tiny persistence layer for the Home dashboard's "Recent analyses" list.

The list lives at ``~/.cellpolaris/recent.json`` as a plain JSON array.  It
is intentionally human-readable so a power user can inspect, edit, or
delete it without launching the GUI.

Why a file (not QSettings)?  CellPolariS is a research tool — users on
shared machines or HPC nodes routinely want to clear history, copy state
between machines, or check what their tool has remembered.  A file on
disk under the user's home is the most transparent option.

Entry shape (one JSON object per analysis)::

    {
        "path":            "/abs/path/Analysis_260514_1230",
        "name":            "Analysis_260514_1230",
        "parent_dir":      "/abs/path",
        "mode":            "fixed" | "live",
        "stages_done":     2,
        "stages_total":    4,
        "last_opened_iso": "2026-05-14T14:22:09"
    }

Public API
----------
    load_recent()    -> List[Dict]
    add_recent(...)  -> List[Dict]    # the updated list, after persistence
    remove_recent(p) -> List[Dict]
    clear_recent()   -> None
    format_relative(iso_str, now=None) -> str   # "today at 14:22" / "yesterday" / "5 days ago"

All file I/O is wrapped in try/except so a corrupt or unreadable
``recent.json`` never raises into the GUI — the worst case is the
"Recent analyses" section silently rendering empty.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional


# ─────────────────────────────────────────────────────────────────────────────
# Storage location
# ─────────────────────────────────────────────────────────────────────────────

_DEFAULT_DIR = Path.home() / ".cellpolaris"
_DEFAULT_FILE = _DEFAULT_DIR / "recent.json"

MAX_ENTRIES = 8


def _storage_path() -> Path:
    """Return the file used for persistence.

    Honors the ``CELLPOLARIS_RECENT_FILE`` environment variable for tests
    and for users who want to relocate the file (e.g. an HPC scratch dir).
    """
    override = os.environ.get("CELLPOLARIS_RECENT_FILE", "").strip()
    if override:
        return Path(override).expanduser()
    return _DEFAULT_FILE


# ─────────────────────────────────────────────────────────────────────────────
# Read / write
# ─────────────────────────────────────────────────────────────────────────────

def _read_raw() -> List[Dict]:
    path = _storage_path()
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    if not isinstance(data, list):
        return []
    # Defensive: drop anything malformed.
    cleaned: List[Dict] = []
    for entry in data:
        if not isinstance(entry, dict):
            continue
        if not entry.get("path"):
            continue
        cleaned.append(entry)
    return cleaned


def _write_raw(entries: List[Dict]) -> None:
    path = _storage_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Atomic-ish: write to a temp file, then rename.
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(entries, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        # Recent-list persistence is best-effort.  A failure here must
        # never bubble into the GUI.
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def load_recent() -> List[Dict]:
    """Return the persisted recent-analyses list (newest first).

    Drops entries whose ``path`` no longer exists on disk — this means
    folders the user deleted manually quietly disappear from the home page
    without needing an explicit "clean up" action.
    """
    entries = _read_raw()
    live: List[Dict] = []
    drifted = False
    for entry in entries:
        p = entry.get("path", "")
        if p and Path(p).exists():
            live.append(entry)
        else:
            drifted = True
    if drifted:
        # Persist the cleaned-up list so the next launch is faster.
        _write_raw(live)
    return live


def add_recent(
    path: str,
    mode: str = "fixed",
    stages_done: int = 0,
    stages_total: int = 4,
    when: Optional[datetime] = None,
) -> List[Dict]:
    """Insert ``path`` at the top of the recent list (newest-first).

    If ``path`` is already present, it is moved to the top and its
    ``mode`` / ``stages_done`` / ``stages_total`` / ``last_opened_iso``
    fields are refreshed in place.  The list is then truncated to
    ``MAX_ENTRIES``.
    """
    p = (path or "").strip()
    if not p:
        return load_recent()
    abs_path = str(Path(p).expanduser().resolve())
    if not Path(abs_path).exists():
        return load_recent()

    if when is None:
        when = datetime.now()
    iso = when.replace(microsecond=0).isoformat()

    entries = _read_raw()
    # Drop any existing entries pointing at the same resolved path.
    entries = [
        e for e in entries
        if str(Path(e.get("path", "")).expanduser().resolve(strict=False)) != abs_path
    ]
    folder = Path(abs_path)
    new_entry: Dict = {
        "path":            abs_path,
        "name":            folder.name,
        "parent_dir":      str(folder.parent),
        "mode":            (mode or "fixed").lower(),
        "stages_done":     int(stages_done),
        "stages_total":    int(stages_total),
        "last_opened_iso": iso,
    }
    entries.insert(0, new_entry)
    entries = entries[:MAX_ENTRIES]
    _write_raw(entries)
    return entries


def remove_recent(path: str) -> List[Dict]:
    """Remove ``path`` from the recent list.  No-op if absent."""
    p = (path or "").strip()
    if not p:
        return load_recent()
    try:
        abs_path = str(Path(p).expanduser().resolve(strict=False))
    except OSError:
        abs_path = p

    entries = _read_raw()
    kept = []
    for entry in entries:
        try:
            entry_abs = str(Path(entry.get("path", "")).expanduser().resolve(strict=False))
        except OSError:
            entry_abs = entry.get("path", "")
        if entry_abs != abs_path:
            kept.append(entry)
    _write_raw(kept)
    return kept


def clear_recent() -> None:
    """Erase the recent list entirely."""
    _write_raw([])


# ─────────────────────────────────────────────────────────────────────────────
# Display helpers
# ─────────────────────────────────────────────────────────────────────────────

def format_relative(iso_str: str, now: Optional[datetime] = None) -> str:
    """Render an ISO timestamp as a friendly relative string.

    Examples:
        "today at 14:22"
        "yesterday at 09:05"
        "3 days ago"
        "2 weeks ago"
        "12 May 2026"      (anything older than ~30 days)
    """
    if not iso_str:
        return ""
    try:
        when = datetime.fromisoformat(iso_str)
    except (TypeError, ValueError):
        return iso_str
    if now is None:
        now = datetime.now()

    today_start = datetime(now.year, now.month, now.day)
    yesterday_start = today_start - timedelta(days=1)

    if when >= today_start:
        return f"today at {when.strftime('%H:%M')}"
    if when >= yesterday_start:
        return f"yesterday at {when.strftime('%H:%M')}"

    days = (today_start - datetime(when.year, when.month, when.day)).days
    if days < 7:
        return f"{days} days ago"
    if days < 30:
        weeks = days // 7
        return f"{weeks} week ago" if weeks == 1 else f"{weeks} weeks ago"
    return when.strftime("%d %b %Y")


def mode_label(mode: str) -> str:
    """Render the stored mode key as a user-facing label."""
    m = (mode or "").lower()
    if m == "live":
        return "Live cell"
    return "Fixed cell"

from __future__ import annotations

"""
CellPolariS - Pipeline Context

Step 1 foundation for the context-driven workflow upgrade.

This module provides:
- PipelineState: immutable-ish snapshot of all workflow data
- PipelineContext: shared reactive state manager passed to every panel
- StageStatusBar: compact stage tracker widget for panel headers
- PrerequisiteBanner: warning banner for unmet upstream stages
- PipelineAwarePanel: optional helper base class for future panel cleanup

Design goals:
- compatibility first: field names match the planned Step 2-8 revisions
- self contained: only standard library + PyQt6
- safe to persist: to_dict / from_dict for QSettings or JSON
- AppConfig bridge: sync_from_app_config() maps the existing GUI config
"""

import dataclasses
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)


PIPELINE_STAGE_ORDER: List[str] = [
    "file_org",
    "segmentation",
    "morphology",
    "polarity",
]

PIPELINE_STAGE_LABELS: Dict[str, str] = {
    "file_org": "1 · File Org",
    "segmentation": "2 · Segment",
    "morphology": "3 · Morph",
    "polarity": "4 · Polarity",
}

DEFAULT_STAGE_DONE: Dict[str, bool] = {
    key: False for key in PIPELINE_STAGE_ORDER
}

# Minimal app palette so the widgets look coherent even before the full UI pass.
CLR_BG = "#0F1923"
CLR_SURFACE = "#131E2A"
CLR_BORDER = "#1E3040"
CLR_TEXT = "#E2EAF0"
CLR_MUTED = "#607080"
CLR_TEAL = "#00C9A7"
CLR_TEAL_DIM = "#4C8B7A"
CLR_WARN = "#F0A500"
CLR_WARN_BG = "#2A1E00"


@dataclass(frozen=True)
class PipelineState:
    """
    Immutable snapshot of the pipeline.

    The field names intentionally match the later Step 2-8 revision plan so the
    panel upgrades can be done with minimal friction.
    """

    # I/O configuration
    data_folder: str = ""
    file_filter: str = ""
    cell_line: str = ""
    condition: str = ""
    experiment_id: str = ""
    is_live: bool = False

    # Existing AppConfig fields that are useful to keep in shared state
    single_channel: bool = False
    time_interval_min: float = 5.0
    total_timepoints: int = 20

    # Save paths from I/O
    save_images_to: str = ""
    save_segmentation_to: str = ""
    save_morphology_to: str = ""
    save_data_to: str = ""

    # Stage outputs
    organized_folder: str = ""
    masks_folder: str = ""
    cells_folder: str = ""
    cells_mask_folder: str = ""
    cells_csv: str = ""
    circular_folder: str = ""
    polarity_csv: str = ""

    # Channel metadata from segmentation
    channel_order: List[str] = field(default_factory=list)
    channel_map: Dict[str, str] = field(default_factory=dict)

    # === CellPolariS dynamic-channel patch (merged from v3.0 upgraded) ===
    # Dataset metadata published by File Organization (or detected by
    # Segmentation when File Org was skipped). Channels are 2-digit
    # zero-padded codes — e.g. ['00', '01', '02'] for w00 / w01 / w02 —
    # matching the standard CellPolariS filename tags that File Org
    # writes during renaming.
    # These fields used to be silently dropped by _normalize_update_kwargs
    # because they weren't declared on the dataclass; declaring them here
    # is what makes the File-Org → Segmentation auto-bridge actually work.
    channels:         List[str] = field(default_factory=list)
    num_channels:     int       = 0
    positions:        List[str] = field(default_factory=list)
    num_positions:    int       = 0
    timepoints:       List[str] = field(default_factory=list)
    num_timepoints:   int       = 0
    zslices:          List[str] = field(default_factory=list)
    num_zslices:      int       = 0
    experiment_ids:   List[str] = field(default_factory=list)
    num_experiments:  int       = 0
    dataset_summary:  Dict[str, List[str]] = field(default_factory=dict)

    # Workflow bookkeeping
    morphology_skipped: bool = False
    stage_done: Dict[str, bool] = field(
        default_factory=lambda: dict(DEFAULT_STAGE_DONE)
    )
    last_updated: str = ""

    # === CellPolariS channel-aware patch v1 ===
    # Optional Layout CSV (plate / channel / combined metadata).
    # Loaded once on the I/O page; broadcast via state_changed.
    layout_csv:        str       = ""
    layout_kind:       str       = "unknown"
    layout_join_keys:  List[str] = field(default_factory=list)
    layout_extra_cols: List[str] = field(default_factory=list)
    layout_df:         Optional[Any] = None    # validated pandas frame, runtime-only

    # Polarity-marker channel chosen on the Polarity tab — used as the
    # default selection in the Clustering panel's channel picker.
    polarity_channel:  str       = ""

    @property
    def analysis_mode(self) -> str:
        """Compatibility alias for older code that stores mode as a string."""
        return "live" if self.is_live else "fixed"

    @property
    def polarity_csv_folder(self) -> str:
        """Compatibility alias used in some earlier drafts."""
        return self.polarity_csv

    def is_stage_done(self, stage: str) -> bool:
        return bool(self.stage_done.get(stage, False))

    def best_segmentation_input(self) -> str:
        return self.organized_folder or self.save_images_to or self.data_folder

    def best_morphology_input(self) -> str:
        if self.cells_folder:
            return self.cells_folder
        if self.masks_folder:
            mf = Path(self.masks_folder)
            return str(mf.parent / "cells") if mf.parent else ""
        return self.organized_folder or self.save_images_to or self.data_folder

    def best_polarity_input(self) -> str:
        return self.circular_folder or self.masks_folder

    def best_leaf_input(self) -> str:
        return self.polarity_csv or self.save_data_to

    def completion_summary(self) -> str:
        done = sum(1 for key in PIPELINE_STAGE_ORDER if self.stage_done.get(key, False))
        return f"{done} / {len(PIPELINE_STAGE_ORDER)} stages complete"

    def to_dict(self) -> Dict[str, Any]:
        # === CellPolariS channel-aware patch v1 ===
        payload = dataclasses.asdict(self)
        # The pandas frame is in-memory only — never persisted.
        payload.pop("layout_df", None)
        return payload

    @classmethod
    def from_dict(cls, payload: Optional[Dict[str, Any]]) -> "PipelineState":
        if not isinstance(payload, dict):
            return cls()

        payload = dict(payload)

        # Backwards compatibility aliases.
        if "analysis_mode" in payload and "is_live" not in payload:
            payload["is_live"] = str(payload.get("analysis_mode", "fixed")).lower() == "live"
        if "polarity_csv_folder" in payload and "polarity_csv" not in payload:
            payload["polarity_csv"] = payload.get("polarity_csv_folder", "")

        allowed = {f.name for f in dataclasses.fields(cls)}
        clean = {k: v for k, v in payload.items() if k in allowed}

        # Normalize stage_done for forward/backward compatibility.
        done = dict(DEFAULT_STAGE_DONE)
        maybe_done = clean.get("stage_done", {})
        if isinstance(maybe_done, dict):
            for key, value in maybe_done.items():
                if key in done:
                    done[key] = bool(value)
        clean["stage_done"] = done

        # Normalize container types.
        if "channel_order" in clean and not isinstance(clean["channel_order"], list):
            clean["channel_order"] = list(clean["channel_order"] or [])
        if "channel_map" in clean and not isinstance(clean["channel_map"], dict):
            clean["channel_map"] = dict(clean["channel_map"] or {})

        return cls(**clean)


class PipelineContext(QObject):
    """
    Shared reactive state manager.

    MainWindow creates exactly one instance and passes it into each panel.
    Panels call update() when their stage completes and listen to
    state_changed to react to upstream results automatically.
    """

    state_changed = pyqtSignal(object)      # emits PipelineState
    stage_completed = pyqtSignal(str, object)
    stage_invalidated = pyqtSignal(str, object)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._state = PipelineState()
        self._console: Optional[Any] = None

    @property
    def state(self) -> PipelineState:
        return self._state

    def attach_console(self, console: Any) -> None:
        self._console = console

    def _log(self, message: str, color: str = CLR_TEAL) -> None:
        if self._console is not None:
            try:
                self._console.log(message, color)
            except Exception:
                logger.debug("Console log forwarding failed", exc_info=True)
        logger.debug(message)

    def _normalize_update_kwargs(self, kwargs: Dict[str, Any]) -> Dict[str, Any]:
        """Handle aliases and light coercion before dataclass replacement."""
        clean = dict(kwargs)

        # Alias support so Step 2 can use is_live while legacy code may still
        # use analysis_mode.
        if "analysis_mode" in clean and "is_live" not in clean:
            clean["is_live"] = str(clean.pop("analysis_mode")).lower() == "live"
        else:
            clean.pop("analysis_mode", None)

        if "polarity_csv_folder" in clean and "polarity_csv" not in clean:
            clean["polarity_csv"] = clean.pop("polarity_csv_folder")
        else:
            clean.pop("polarity_csv_folder", None)

        allowed = {f.name for f in dataclasses.fields(PipelineState)}
        filtered = {k: v for k, v in clean.items() if k in allowed}

        # Path-like values are common in this app; normalize them to strings.
        for key, value in list(filtered.items()):
            if isinstance(value, Path):
                filtered[key] = str(value)
            elif value is None and key not in {"channel_map", "channel_order", "stage_done"}:
                field_info = next((f for f in dataclasses.fields(PipelineState) if f.name == key), None)
                if field_info is not None and field_info.type in (str, Optional[str]):
                    filtered[key] = ""

        return filtered

    def update(self, **kwargs: Any) -> PipelineState:
        """Update one or more fields and emit the new state."""
        clean = self._normalize_update_kwargs(kwargs)
        if not clean:
            return self._state

        self._state = dataclasses.replace(
            self._state,
            last_updated=datetime.now().isoformat(timespec="seconds"),
            **clean,
        )
        self.state_changed.emit(self._state)
        return self._state

    def mark_done(self, stage: str) -> PipelineState:
        if stage not in DEFAULT_STAGE_DONE:
            self._log(f"Unknown pipeline stage ignored: {stage}", CLR_WARN)
            return self._state

        done = dict(self._state.stage_done)
        done[stage] = True

        extra: Dict[str, Any] = {"stage_done": done}
        if stage == "morphology":
            extra["morphology_skipped"] = False

        state = self.update(**extra)
        self.stage_completed.emit(stage, state)
        return state

    def mark_skipped(self, stage: str, reason: str = "") -> PipelineState:
        """
        Mark an optional stage as intentionally skipped.

        For the current pipeline this is mainly used by Morphology.
        """
        if stage not in DEFAULT_STAGE_DONE:
            self._log(f"Unknown pipeline stage ignored: {stage}", CLR_WARN)
            return self._state

        done = dict(self._state.stage_done)
        done[stage] = True

        extra: Dict[str, Any] = {"stage_done": done}
        if stage == "morphology":
            extra["morphology_skipped"] = True

        state = self.update(**extra)
        msg = f"{PIPELINE_STAGE_LABELS.get(stage, stage)} skipped"
        if reason:
            msg = f"{msg}: {reason}"
        self._log(msg, CLR_MUTED)
        self.stage_completed.emit(stage, state)
        return state

    def reset_downstream(self, from_stage: str) -> PipelineState:
        """
        Invalidate a stage and everything after it.

        Typical usage after a successful segmentation rerun:
            ctx.reset_downstream("morphology")

        That clears morphology and polarity completion/output fields while
        keeping the fresh segmentation outputs intact.
        """
        if from_stage not in PIPELINE_STAGE_ORDER:
            return self._state

        start = PIPELINE_STAGE_ORDER.index(from_stage)
        affected = PIPELINE_STAGE_ORDER[start:]

        done = dict(self._state.stage_done)
        changed = False
        for stage in affected:
            if done.get(stage, False):
                done[stage] = False
                changed = True

        cleared_fields = self._cleared_fields_for_invalidated_stages(affected)
        current_dict = self._state.to_dict()
        for key, value in cleared_fields.items():
            if current_dict.get(key) != value:
                changed = True
                break

        if not changed:
            return self._state

        payload = {"stage_done": done}
        payload.update(cleared_fields)
        state = self.update(**payload)

        for stage in affected:
            self.stage_invalidated.emit(stage, state)

        return state

    def _cleared_fields_for_invalidated_stages(self, stages: Sequence[str]) -> Dict[str, Any]:
        fields: Dict[str, Any] = {}
        for stage in stages:
            if stage == "file_org":
                fields.update({
                    "organized_folder": "",
                    "masks_folder": "",
                    "cells_folder": "",
                    "cells_mask_folder": "",
                    "cells_csv": "",
                    "channel_order": [],
                    "channel_map": {},
                    "circular_folder": "",
                    "polarity_csv": "",
                    "morphology_skipped": False,
                })
            elif stage == "segmentation":
                fields.update({
                    "masks_folder": "",
                    "cells_folder": "",
                    "cells_mask_folder": "",
                    "cells_csv": "",
                    "channel_order": [],
                    "channel_map": {},
                    "circular_folder": "",
                    "polarity_csv": "",
                    "morphology_skipped": False,
                })
            elif stage == "morphology":
                fields.update({
                    "circular_folder": "",
                    "polarity_csv": "",
                    "morphology_skipped": False,
                })
            elif stage == "polarity":
                fields.update({
                    "polarity_csv": "",
                })
        return fields

    def sync_from_app_config(self, config: Any) -> PipelineState:
        """
        Bridge existing AppConfig into PipelineState.

        This keeps Step 2 simple: MainWindow can push the current I/O config
        into the shared context without panel-specific patching.
        """
        if config is None:
            return self._state

        is_live = False
        try:
            is_live = bool(config.is_live())
        except Exception:
            mode = str(getattr(config, "analysis_mode", "fixed")).lower()
            is_live = mode == "live"

        return self.update(
            data_folder=getattr(config, "data_folder", "") or "",
            file_filter=getattr(config, "file_filter", "") or "",
            is_live=is_live,
            single_channel=bool(getattr(config, "single_channel", False)),
            save_images_to=getattr(config, "save_images_to", "") or "",
            save_segmentation_to=getattr(config, "save_segmentation_to", "") or "",
            save_morphology_to=getattr(config, "save_morphology_to", "") or "",
            save_data_to=getattr(config, "save_data_to", "") or "",
            time_interval_min=float(getattr(config, "time_interval_min", 5.0) or 5.0),
            total_timepoints=int(getattr(config, "total_timepoints", 20) or 20),
        )

    def clear(self) -> PipelineState:
        self._state = PipelineState()
        self.state_changed.emit(self._state)
        return self._state

    def to_dict(self) -> Dict[str, Any]:
        return self._state.to_dict()

    def restore_from_dict(self, payload: Optional[Dict[str, Any]]) -> PipelineState:
        self._state = PipelineState.from_dict(payload)
        self.state_changed.emit(self._state)
        return self._state

    def snapshot(self) -> PipelineState:
        return PipelineState.from_dict(self.to_dict())

    def __repr__(self) -> str:
        return (
            f"<PipelineContext mode={self._state.analysis_mode!r} "
            f"done={self._state.completion_summary()!r}>"
        )


class StageStatusBar(QWidget):
    """
    Compact horizontal progress tracker shown at the top of a panel.

    Green dot = done, amber dot = current, gray = not yet run.
    """

    STAGES = [
        ("file_org", "1 · File Org"),
        ("segmentation", "2 · Segment"),
        ("morphology", "3 · Morph"),
        ("polarity", "4 · Polarity"),
    ]

    def __init__(
        self,
        current_stage: str,
        ctx: Optional[PipelineContext] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._current = current_stage
        self._dots: Dict[str, QLabel] = {}
        self._labels: Dict[str, QLabel] = {}

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"QWidget {{ background:{CLR_SURFACE}; border-bottom:1px solid {CLR_BORDER}; }}"
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(0)

        for key, label in self.STAGES:
            dot = QLabel("●")
            dot.setStyleSheet(f"font-size:10px; color:{CLR_MUTED}; background:transparent;")
            lbl = QLabel(label)
            lbl.setStyleSheet(
                f"font-size:11px; color:{CLR_MUTED}; margin-right:16px; background:transparent;"
            )
            self._dots[key] = dot
            self._labels[key] = lbl
            lay.addWidget(dot)
            lay.addWidget(lbl)

        lay.addStretch(1)

        if ctx is not None:
            ctx.state_changed.connect(self.update_state)
            self.update_state(ctx.state)

    def update_state(self, state: PipelineState) -> None:
        for key, dot in self._dots.items():
            lbl = self._labels[key]
            if state.stage_done.get(key, False):
                dot.setStyleSheet(f"font-size:10px; color:{CLR_TEAL}; background:transparent;")
                lbl_color = CLR_TEAL_DIM if key != self._current else CLR_TEAL
                lbl_weight = "700" if key == self._current else "400"
            elif key == self._current:
                dot.setStyleSheet(f"font-size:10px; color:{CLR_WARN}; background:transparent;")
                lbl_color = CLR_TEAL
                lbl_weight = "700"
            else:
                dot.setStyleSheet(f"font-size:10px; color:{CLR_MUTED}; background:transparent;")
                lbl_color = CLR_MUTED
                lbl_weight = "400"

            lbl.setStyleSheet(
                f"font-size:11px; color:{lbl_color}; font-weight:{lbl_weight}; "
                f"margin-right:16px; background:transparent;"
            )


class PrerequisiteBanner(QFrame):
    """
    Yellow warning banner shown when an upstream stage has not been completed.
    """

    def __init__(
        self,
        required_stage: str,
        message: str,
        ctx: Optional[PipelineContext] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._required = required_stage
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            f"""
            QFrame {{
                background:{CLR_WARN_BG};
                border:1px solid {CLR_WARN};
                border-radius:8px;
            }}
            """
        )

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        icon = QLabel("!")
        icon.setStyleSheet(f"color:{CLR_WARN}; font-size:16px; font-weight:700; background:transparent;")

        msg = QLabel(message)
        msg.setStyleSheet(f"color:{CLR_WARN}; font-size:12px; background:transparent;")
        msg.setWordWrap(True)

        dismiss = QPushButton("x")
        dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        dismiss.setFixedSize(20, 20)
        dismiss.setStyleSheet(
            f"""
            QPushButton {{
                background:transparent;
                border:1px solid {CLR_WARN};
                border-radius:10px;
                color:{CLR_WARN};
                font-size:10px;
                font-weight:700;
            }}
            QPushButton:hover {{
                background:{CLR_WARN};
                color:{CLR_WARN_BG};
            }}
            """
        )
        dismiss.clicked.connect(self.hide)

        lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        lay.addWidget(msg, 1)
        lay.addWidget(dismiss, 0, Qt.AlignmentFlag.AlignTop)

        self.hide()

        if ctx is not None:
            ctx.state_changed.connect(self.update_state)
            self.update_state(ctx.state)

    def update_state(self, state: PipelineState) -> None:
        is_done = state.stage_done.get(self._required, False)
        self.setVisible(not is_done)


class PipelineAwarePanel(QWidget):
    """
    Optional helper base class for future panel cleanup.

    Existing panels do not have to inherit from this immediately. It is here so
    later refactors can standardize the repetitive context wiring in one place.
    """

    def __init__(
        self,
        *,
        stage_key: str,
        console: Any = None,
        ctx: Optional[PipelineContext] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._stage_key = stage_key
        self._console = console
        self._ctx: Optional[PipelineContext] = None
        self.bind_context(ctx)

    def bind_context(self, ctx: Optional[PipelineContext]) -> None:
        if self._ctx is not None:
            try:
                self._ctx.state_changed.disconnect(self._on_state_changed)
            except Exception:
                pass
        self._ctx = ctx
        if self._ctx is not None:
            self._ctx.state_changed.connect(self._on_state_changed)
            self._on_state_changed(self._ctx.state)

    def _on_state_changed(self, state: PipelineState) -> None:
        """Override in subclasses."""

    def _safe_fill(self, widget: Any, value: str) -> None:
        if not value or widget is None:
            return
        try:
            text = widget.text().strip()
        except Exception:
            return
        if not text:
            try:
                widget.setText(value)
            except Exception:
                return

    def _sync_mode(self, fixed_button: Any, live_button: Any, is_live: bool) -> None:
        try:
            from PyQt6.QtCore import QSignalBlocker
            with QSignalBlocker(fixed_button), QSignalBlocker(live_button):
                fixed_button.setChecked(not is_live)
                live_button.setChecked(is_live)
        except Exception:
            logger.debug("Mode radio sync failed", exc_info=True)

    def _push_results(self, **fields: Any) -> None:
        if self._ctx is None:
            return
        self._ctx.update(**fields)
        self._ctx.mark_done(self._stage_key)


def create_context(parent: Optional[QObject] = None) -> PipelineContext:
    return PipelineContext(parent)


__all__ = [
    "PIPELINE_STAGE_ORDER",
    "PIPELINE_STAGE_LABELS",
    "PipelineState",
    "PipelineContext",
    "StageStatusBar",
    "PrerequisiteBanner",
    "PipelineAwarePanel",
    "create_context",
]

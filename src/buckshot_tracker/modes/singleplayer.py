from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Callable

from .base import BaseMode
from ..utils import Item, normalize_shell, safe_int


SP_EVENT_PATTERNS = ("buckshot_sp_events_*.jsonl", "buckshot_events_*.jsonl")

MANAGED_AUTOLOAD_NAME = "BuckshotTrackerSP"
MANAGED_SCRIPT_NAME = "buckshot_tracker_sp.gd"
LEGACY_MANAGED_OVERRIDE = (
    "; managed by Buckshot Tracker\n"
    "[autoload]\n"
    f'{MANAGED_AUTOLOAD_NAME}="*res://mods/{MANAGED_SCRIPT_NAME}"\n'
)


class SingleplayerMode(BaseMode):
    def __init__(
        self,
        project_root: Path,
        game_dir: Path,
        user_data_dir: Path,
        runtime_dir: Path,
        is_game_running: Callable[[], bool],
    ) -> None:
        super().__init__()
        self.project_root = project_root
        self.game_dir = game_dir
        self.user_data_dir = user_data_dir
        self.runtime_dir = runtime_dir
        self._is_game_running = is_game_running

        self.sp_listener_source = self.project_root / "mod" / MANAGED_SCRIPT_NAME
        self.sp_listener_target = self.game_dir / "mods" / MANAGED_SCRIPT_NAME
        self.override_target = self.game_dir / "override.cfg"
        self.override_backup_path = self.runtime_dir / "override.cfg.bak"
        self.script_backup_path = self.runtime_dir / f"{MANAGED_SCRIPT_NAME}.bak"

        self._sp_log_path: Path | None = None
        self._sp_log_offset = 0
        self._sp_started_at = 0.0

    def _reset_mode_runtime(self) -> None:
        self._sp_log_path = None
        self._sp_log_offset = 0

    def start_tracking(self) -> str:
        self._install_hook()
        self.active = True
        self.reset_session()
        self.active = True
        self._sp_started_at = time.time()
        if self._is_game_running():
            self.status_message = (
                "Singleplayer hook installed. Restart Buckshot Roulette if it was already open, "
                "because the listener loads on game startup."
            )
        else:
            self.status_message = (
                "Singleplayer hook installed. Launch Buckshot Roulette and start a round to begin tracking."
            )
        return self.status_message

    def stop_tracking(self) -> str:
        self.active = False
        self._uninstall_hook()
        if self._is_game_running():
            self.status_message = (
                "Singleplayer hook removed from disk. A running game keeps the already-loaded listener "
                "until restart, but future launches are clean."
            )
        else:
            self.status_message = "Singleplayer hook removed. Game folder restored."
        return self.status_message

    def cleanup_for_exit(self) -> str:
        self.active = False
        self._uninstall_hook()
        if self._is_game_running():
            self.status_message = (
                "Exited. Singleplayer files were removed from disk; restart the game later to unload "
                "the current in-memory listener."
            )
        else:
            self.status_message = "Exited. Singleplayer files were removed and the game folder was restored."
        return self.status_message

    def update(self) -> None:
        self._update_from_events()

    def source_kind(self) -> str:
        return "singleplayer event log"

    def source_path(self) -> str:
        if self._sp_log_path is not None:
            return str(self._sp_log_path)
        return str(self.user_data_dir)

    def _managed_override_content(self) -> str:
        script_path = self.sp_listener_target.resolve().as_posix()
        return (
            "; managed by Buckshot Tracker\n"
            "[autoload]\n"
            f'{MANAGED_AUTOLOAD_NAME}="*{script_path}"\n'
        )

    def _update_from_events(self) -> None:
        newest_candidate = self._find_log_path(self._sp_log_path)
        if newest_candidate is not None and newest_candidate != self._sp_log_path:
            self._sp_log_path = newest_candidate
            self._sp_log_offset = 0

        if self._sp_log_path is None:
            self._sp_log_path = newest_candidate or self._find_log_path()
            if self._sp_log_path is None:
                self.status_message = (
                    f"Waiting for singleplayer event log in {self.user_data_dir}. "
                    "Start Buckshot Roulette after enabling singleplayer mode."
                )
                return

        if not self._sp_log_path.exists():
            self._sp_log_path = None
            self._sp_log_offset = 0
            return

        current_size = self._sp_log_path.stat().st_size
        if current_size < self._sp_log_offset:
            self._bootstrap_from_log()
            return

        if self._sp_log_offset == 0 and current_size > 0:
            self._bootstrap_from_log()
            return

        with self._sp_log_path.open("r", encoding="utf-8", errors="ignore") as handle:
            handle.seek(self._sp_log_offset)
            for line in handle:
                self._parse_line(line.rstrip("\n"), emit_events=True)
            self._sp_log_offset = handle.tell()

    def _bootstrap_from_log(self) -> None:
        if self._sp_log_path is None or not self._sp_log_path.exists():
            return
        current_path = self._find_log_path(self._sp_log_path) or self._sp_log_path
        self.reset_session()
        self.active = True
        self._sp_log_path = current_path
        text = current_path.read_text(encoding="utf-8", errors="ignore")
        self._sp_log_offset = current_path.stat().st_size
        for line in text.splitlines():
            self._parse_line(line, emit_events=False)
        self.status_message = (
            f"Tracking enabled in singleplayer mode. Reading {current_path.name}; "
            "history was bootstrapped quietly."
        )

    def _find_log_path(self, preferred: Path | None = None) -> Path | None:
        candidates: list[tuple[float, Path]] = []
        if preferred is not None and preferred.exists():
            candidates.append((preferred.stat().st_mtime, preferred))
        lower_bound = self._sp_started_at - 2.0 if self._sp_started_at else 0.0
        for pattern in SP_EVENT_PATTERNS:
            for path in self.user_data_dir.glob(pattern):
                if path.is_file() and path.stat().st_mtime >= lower_bound:
                    candidates.append((path.stat().st_mtime, path))
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    def _parse_line(self, line: str, emit_events: bool) -> None:
        if not line.strip():
            return
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            return

        event_name = entry.get("event", "")
        payload = entry.get("payload", {})
        if not isinstance(payload, dict):
            payload = {}

        if event_name == "listener_started":
            return

        if event_name == "round_changed":
            self.state.round_index = safe_int(payload.get("round_index"), self.state.round_index)
            self._record_event(f"Round {self.state.round_index} started", emit_events)
            return

        if event_name == "sequence_loaded":
            sequence = payload.get("sequence") or payload.get("after") or []
            if isinstance(sequence, list):
                self._apply_new_sequence(sequence, emit_events)
            return

        if event_name == "burner_phone_hint":
            shell = normalize_shell(payload.get("shell", ""))
            index = safe_int(payload.get("index"), -1)
            if shell and index >= 1 and self._is_valid_hint_index(index):
                self._set_phone_hint(shell, index, emit_events)
            else:
                self._record_event("Burner phone: no hint", emit_events)
            return

        if event_name == "chamber_revealed":
            shell = normalize_shell(payload.get("shell", ""))
            source = str(payload.get("source", "magnifying glass")).strip() or "magnifying glass"
            if shell:
                self.state.current_shell_known = shell
                self.state.current_shell_reason = source
                self._record_event(f"Current shell revealed as {shell} ({source})", emit_events)
            return

        if event_name == "chamber_state_changed":
            if payload.get("caused_by") == "inverter":
                self._apply_inverter(emit_events)
            else:
                self._record_event("Chamber changed without explicit inverter cause.", emit_events)
            return

        if event_name == "shell_consumed_by_shot":
            reported_shell = normalize_shell(payload.get("removed_shell", ""))
            if not reported_shell:
                reported_shell = normalize_shell(payload.get("shot_kind", ""))
            if not reported_shell:
                return
            original_shell = self._resolve_shell_after_pending_inverters(reported_shell)
            self._clear_current_shell_knowledge()
            self._consume_shell(original_shell)
            self._advance_phone_hint(emit_events)
            self._record_event(
                f"Shot consumed {original_shell} (reported {reported_shell}) "
                f"(live={self.state.remaining_live} blank={self.state.remaining_blank})",
                emit_events,
            )
            return

        if event_name in {"shell_ejected_by_beer", "shell_ejected", "shell_advanced"}:
            reported_shell = normalize_shell(payload.get("removed_shell", ""))
            if not reported_shell:
                return
            original_shell = self._resolve_shell_after_pending_inverters(reported_shell)
            self._clear_current_shell_knowledge()
            self._consume_shell(original_shell)
            self._advance_phone_hint(emit_events)
            if event_name == "shell_ejected_by_beer":
                message = (
                    f"Beer ejected {original_shell} "
                    f"(live={self.state.remaining_live} blank={self.state.remaining_blank})"
                )
            else:
                message = (
                    f"Shell removed {original_shell} "
                    f"(live={self.state.remaining_live} blank={self.state.remaining_blank})"
                )
            self._record_event(message, emit_events)
            return

        if event_name == "item_used":
            item = Item.from_label(str(payload.get("item", "")))
            if item in {Item.HANDSAW, Item.MAGNIFYING_GLASS, Item.BURNER_PHONE}:
                self._record_event(f"Item used: {item.label}", emit_events)

    def _install_hook(self) -> None:
        if not self.sp_listener_source.exists():
            raise FileNotFoundError(f"Missing singleplayer hook template: {self.sp_listener_source}")

        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.sp_listener_target.parent.mkdir(parents=True, exist_ok=True)

        script_body = self.sp_listener_source.read_text(encoding="utf-8")
        managed_override = self._managed_override_content()
        self._backup_if_needed(
            self.override_target,
            self.override_backup_path,
            (managed_override, LEGACY_MANAGED_OVERRIDE),
        )
        self._backup_if_needed(self.sp_listener_target, self.script_backup_path, script_body)

        self.override_target.write_text(managed_override, encoding="utf-8", newline="\n")
        self.sp_listener_target.write_text(script_body, encoding="utf-8", newline="\n")

    def _uninstall_hook(self) -> None:
        self._restore_or_remove(
            self.override_target,
            self.override_backup_path,
            (self._managed_override_content(), LEGACY_MANAGED_OVERRIDE),
        )
        managed_script_body = self.sp_listener_source.read_text(encoding="utf-8") if self.sp_listener_source.exists() else ""
        self._restore_or_remove(self.sp_listener_target, self.script_backup_path, managed_script_body)

    def _backup_if_needed(
        self,
        target: Path,
        backup_path: Path,
        managed_contents: str | tuple[str, ...],
    ) -> None:
        if isinstance(managed_contents, str):
            managed_candidates = {managed_contents}
        else:
            managed_candidates = set(managed_contents)
        if target.exists():
            current_content = target.read_text(encoding="utf-8", errors="ignore")
            if current_content not in managed_candidates:
                backup_path.write_text(current_content, encoding="utf-8", newline="\n")
                return
        if backup_path.exists():
            backup_path.unlink()

    def _restore_or_remove(
        self,
        target: Path,
        backup_path: Path,
        managed_contents: str | tuple[str, ...],
    ) -> None:
        if isinstance(managed_contents, str):
            managed_candidates = {managed_contents}
        else:
            managed_candidates = set(managed_contents)
        if backup_path.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(backup_path.read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
            backup_path.unlink()
            return

        if not target.exists():
            return
        current_content = target.read_text(encoding="utf-8", errors="ignore")
        if current_content in managed_candidates:
            target.unlink()

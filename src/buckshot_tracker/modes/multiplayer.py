from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .base import BaseMode
from ..utils import Item, item_name_for_id, normalize_shell, safe_int


PACKET_RE = re.compile(r"sorting packet:\s+(\{.*\})$")
STEAM_NAME_RE = re.compile(r"steam name \.\.\. (?P<name>.+)$")


class MultiplayerMode(BaseMode):
    def __init__(self, log_path: Path) -> None:
        super().__init__()
        self.log_path = log_path
        self._log_offset = 0

    def _reset_mode_runtime(self) -> None:
        self._log_offset = 0

    def start_tracking(self) -> str:
        self.active = True
        self.reset_session()
        self.active = True
        self._bootstrap_from_log()
        self.status_message = (
            "Tracking enabled in multiplayer mode. Reading godot.log only; game files untouched. "
            "History was bootstrapped quietly."
        )
        return self.status_message

    def stop_tracking(self) -> str:
        self.active = False
        self.status_message = "Tracking paused. Multiplayer mode never modifies the game."
        return self.status_message

    def cleanup_for_exit(self) -> str:
        self.active = False
        self.status_message = "Exited. Multiplayer mode never touched the game."
        return self.status_message

    def update(self) -> None:
        self._update_from_log()

    def source_kind(self) -> str:
        return "godot.log"

    def source_path(self) -> str:
        return str(self.log_path)

    def _bootstrap_from_log(self) -> None:
        self.reset_session()
        self.active = True
        if not self.log_path.exists():
            self.status_message = f"Waiting for log file: {self.log_path}"
            return
        text = self.log_path.read_text(encoding="utf-8", errors="ignore")
        self._log_offset = self.log_path.stat().st_size
        for line in text.splitlines():
            self._parse_line(line, emit_events=False)

    def _update_from_log(self) -> None:
        if not self.log_path.exists():
            self.status_message = f"Waiting for log file: {self.log_path}"
            return

        current_size = self.log_path.stat().st_size
        if current_size < self._log_offset:
            self._bootstrap_from_log()
            return

        if self._log_offset == 0 and current_size > 0:
            self._bootstrap_from_log()
            return

        with self.log_path.open("r", encoding="utf-8", errors="ignore") as handle:
            handle.seek(self._log_offset)
            for line in handle:
                self._parse_line(line.rstrip("\n"), emit_events=True)
            self._log_offset = handle.tell()

    def _parse_line(self, line: str, emit_events: bool) -> None:
        self._parse_local_user_name(line)
        packet_match = PACKET_RE.search(line)
        if not packet_match:
            return

        try:
            packet = json.loads(packet_match.group(1))
        except json.JSONDecodeError:
            return

        alias = packet.get("packet alias", "")
        if alias == "first round routine":
            self.state.round_index = int(packet.get("active_round_index", self.state.round_index))
            self._record_event(f"Round {self.state.round_index} started", emit_events)
            return

        if alias == "load shotgun routine":
            sequence_dict = packet.get("sequence_dictionary", {})
            visible = sequence_dict.get("sequence_visible") or sequence_dict.get("sequence") or []
            self._apply_new_sequence(visible, emit_events)
            return

        if alias == "interact with item":
            self._apply_item_interaction(packet, emit_events)
            return

        if alias == "shoot user":
            self._apply_shot(packet, emit_events)

    def _parse_local_user_name(self, line: str) -> None:
        if self.state.local_user_name:
            return
        match = STEAM_NAME_RE.search(line)
        if match:
            self.state.local_user_name = match.group("name").strip()

    def _apply_item_interaction(self, packet: dict[str, Any], emit_events: bool) -> None:
        item_id = int(packet.get("item_id", -1))
        item = Item.from_id(item_id)

        if item == Item.BEER:
            reported_shell = normalize_shell(packet.get("current_shell_in_chamber", ""))
            original_shell = self._resolve_shell_after_pending_inverters(reported_shell)
            self._clear_current_shell_knowledge()
            self._consume_shell(original_shell)
            self._advance_phone_hint(emit_events)
            self._record_event(
                f"Beer ejected {original_shell} (live={self.state.remaining_live} blank={self.state.remaining_blank})",
                emit_events,
            )
            return

        if item == Item.BURNER_PHONE:
            hint_shell = normalize_shell(packet.get("phone_verbal_shell", ""))
            hint_index = safe_int(packet.get("phone_verbal_index", ""), -1)
            if hint_shell and hint_index >= 1:
                self._set_phone_hint(hint_shell, hint_index, emit_events)
            else:
                self._record_event("Burner phone: no hint", emit_events)
            return

        if item == Item.INVERTER:
            self._apply_inverter(emit_events)
            return

        if item == Item.MAGNIFYING_GLASS:
            self._record_event(
                "Magnifying glass used. Hidden chamber info intentionally not shown in multiplayer mode.",
                emit_events,
            )
            return

        if item == Item.HANDSAW:
            self._record_event(f"Item used: {item.label}", emit_events)
            return

        if item is None:
            self._record_event(f"Item used: {item_name_for_id(item_id)}", emit_events)

    def _apply_shot(self, packet: dict[str, Any], emit_events: bool) -> None:
        reported_shell = normalize_shell(packet.get("shooter_shell", ""))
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

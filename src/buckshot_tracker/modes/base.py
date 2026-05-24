from __future__ import annotations

from collections import deque
from typing import Any

from ..state import PhoneHint, State
from ..utils import flip_shell, normalize_shell


class BaseMode:
    def __init__(self) -> None:
        self.active = False
        self.status_message = ""
        self.recent_events: deque[str] = deque(maxlen=40)
        self._state = State()
        self._pending_inverters = 0

    @property
    def state(self) -> State:
        return self._state

    def copy_state(self) -> State:
        hint = self._state.phone_hint
        return State(
            round_index=self._state.round_index,
            sequence_epoch=self._state.sequence_epoch,
            remaining_live=self._state.remaining_live,
            remaining_blank=self._state.remaining_blank,
            remaining_total=self._state.remaining_total,
            current_shell_known=self._state.current_shell_known,
            current_shell_reason=self._state.current_shell_reason,
            phone_hint=PhoneHint(hint.shell, hint.original_index, hint.current_index) if hint else None,
            local_user_name=self._state.local_user_name,
        )

    def reset_session(self) -> None:
        self.recent_events.clear()
        self._state = State()
        self._pending_inverters = 0
        self._reset_mode_runtime()

    def _reset_mode_runtime(self) -> None:
        pass

    def update(self) -> None:
        raise NotImplementedError

    def source_kind(self) -> str:
        raise NotImplementedError

    def source_path(self) -> str:
        raise NotImplementedError

    def _apply_new_sequence(self, visible_sequence: list[Any], emit_events: bool) -> None:
        lives = sum(1 for shell in visible_sequence if normalize_shell(shell) == "live")
        blanks = sum(1 for shell in visible_sequence if normalize_shell(shell) == "blank")
        self._state.sequence_epoch += 1
        self._state.remaining_live = lives
        self._state.remaining_blank = blanks
        self._state.remaining_total = lives + blanks
        self._state.current_shell_known = ""
        self._state.current_shell_reason = ""
        self._state.phone_hint = None
        self._pending_inverters = 0
        self._record_event(f"Loaded sequence: live={lives} blank={blanks}", emit_events)

    def _apply_inverter(self, emit_events: bool) -> None:
        self._pending_inverters += 1
        if self._state.phone_hint and self._state.phone_hint.current_index == 1:
            self._state.phone_hint.shell = flip_shell(self._state.phone_hint.shell)
            self._state.current_shell_known = self._state.phone_hint.shell
            self._state.current_shell_reason = "burner phone + inverter"
            self._record_event(f"Inverter used. {self._state.phone_hint.status}", emit_events)
            return

        if self._state.current_shell_known:
            self._state.current_shell_known = flip_shell(self._state.current_shell_known)
            if self._state.current_shell_reason:
                self._state.current_shell_reason = f"{self._state.current_shell_reason} + inverter"
            else:
                self._state.current_shell_reason = "inverter"
            self._record_event(
                f"Inverter used. Current shell is now {self._state.current_shell_known}.",
                emit_events,
            )
            return

        self._record_event(
            "Inverter used. Counts will resolve on the next shell removal.",
            emit_events,
        )

    def _set_phone_hint(self, shell: str, index: int, emit_events: bool) -> None:
        self._state.phone_hint = PhoneHint(shell=shell, original_index=index, current_index=index)
        if index == 1:
            self._state.current_shell_known = shell
            self._state.current_shell_reason = "burner phone"
        self._record_event(f"Burner phone: {self._state.phone_hint.status}", emit_events)

    def _is_valid_hint_index(self, index: int) -> bool:
        if index < 1:
            return False
        if self._state.remaining_total > 0 and index > self._state.remaining_total:
            return False
        return True

    def _resolve_shell_after_pending_inverters(self, reported_shell: str) -> str:
        if not reported_shell:
            return reported_shell
        if self._pending_inverters % 2 == 1:
            original_shell = flip_shell(reported_shell)
        else:
            original_shell = reported_shell
        self._pending_inverters = 0
        return original_shell

    def _clear_current_shell_knowledge(self) -> None:
        self._state.current_shell_known = ""
        self._state.current_shell_reason = ""

    def _consume_shell(self, shell: str) -> None:
        if shell == "live" and self._state.remaining_live > 0:
            self._state.remaining_live -= 1
        elif shell == "blank" and self._state.remaining_blank > 0:
            self._state.remaining_blank -= 1
        if self._state.remaining_live >= 0 and self._state.remaining_blank >= 0:
            self._state.remaining_total = self._state.remaining_live + self._state.remaining_blank

    def _advance_phone_hint(self, emit_events: bool) -> None:
        hint = self._state.phone_hint
        if hint is None:
            return

        if hint.current_index <= 0:
            self._state.phone_hint = None
            self._clear_current_shell_knowledge()
            return

        if hint.current_index == 1:
            self._record_event(f"Resolved burner phone shell: {hint.shell}", emit_events)
            self._state.phone_hint = None
            self._clear_current_shell_knowledge()
            return

        hint.current_index -= 1
        if hint.current_index == 1:
            self._state.current_shell_known = hint.shell
            self._state.current_shell_reason = "burner phone"
        self._record_event(f"Hint update: {hint.status}", emit_events)

    def _record_event(self, message: str, emit_events: bool) -> None:
        if emit_events:
            self.recent_events.append(message)

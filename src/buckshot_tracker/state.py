from __future__ import annotations

from dataclasses import dataclass, field


MODE_MULTIPLAYER = "multiplayer"
MODE_SINGLEPLAYER = "singleplayer"
MODE_ORDER = (MODE_MULTIPLAYER, MODE_SINGLEPLAYER)


def ordinal(value: int) -> str:
    if value == 1:
        return "1st"
    if value == 2:
        return "2nd"
    if value == 3:
        return "3rd"
    return f"{value}th"


@dataclass(slots=True)
class PhoneHint:
    shell: str
    original_index: int
    current_index: int

    @property
    def status(self) -> str:
        if self.current_index <= 0:
            return "No active hint."
        if self.current_index == 1:
            return f"Current shell is {self.shell}."
        return f"{ordinal(self.current_index)} shell is {self.shell}."


@dataclass(slots=True)
class State:
    round_index: int = -1
    sequence_epoch: int = 0
    remaining_live: int = -1
    remaining_blank: int = -1
    remaining_total: int = -1
    current_shell_known: str = ""
    current_shell_reason: str = ""
    phone_hint: PhoneHint | None = None
    local_user_name: str = ""


@dataclass(slots=True)
class Snapshot:
    active: bool
    game_running: bool
    mode: str
    state: State
    recent_events: list[str] = field(default_factory=list)
    status_message: str = ""
    game_dir: str = ""
    source_kind: str = ""
    source_path: str = ""


def display_mode(mode: str) -> str:
    if mode == MODE_SINGLEPLAYER:
        return "singleplayer"
    return "multiplayer"


def mode_summary(mode: str) -> str:
    if mode == MODE_SINGLEPLAYER:
        return "Singleplayer installs a temporary listener while tracking is active."
    return "Multiplayer stays fully external and only reads godot.log."

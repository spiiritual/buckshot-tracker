from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .modes.multiplayer import MultiplayerMode
from .modes.singleplayer import SingleplayerMode
from .state import (
    MODE_MULTIPLAYER,
    MODE_ORDER,
    MODE_SINGLEPLAYER,
    Snapshot,
    display_mode,
    mode_summary,
)


APPDATA = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
DEFAULT_GAME_DIR = (
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    / "Steam"
    / "steamapps"
    / "common"
    / "Buckshot Roulette"
    / "Buckshot Roulette_windows"
)
DEFAULT_USER_DATA_DIR = APPDATA / "Godot" / "app_userdata" / "Buckshot Roulette"
DEFAULT_LOG_PATH = DEFAULT_USER_DATA_DIR / "logs" / "godot.log"


class Manager:
    def __init__(self, project_root: Path) -> None:
        self.project_root = project_root
        self.game_dir = Path(os.environ.get("BUCKSHOT_GAME_DIR", DEFAULT_GAME_DIR))
        self.user_data_dir = Path(os.environ.get("BUCKSHOT_USER_DATA_DIR", DEFAULT_USER_DATA_DIR))
        self.log_path = Path(os.environ.get("BUCKSHOT_LOG_PATH", self.user_data_dir / "logs" / "godot.log"))
        self.runtime_dir = self.project_root / ".tracker_runtime"
        self._mode = MODE_MULTIPLAYER
        self._status_message = "Paused. Multiplayer is modless; singleplayer is installed only on demand."
        self._trackers = {
            MODE_MULTIPLAYER: MultiplayerMode(self.log_path),
            MODE_SINGLEPLAYER: SingleplayerMode(
                project_root=self.project_root,
                game_dir=self.game_dir,
                user_data_dir=self.user_data_dir,
                runtime_dir=self.runtime_dir,
                is_game_running=self._is_game_running,
            ),
        }

    def toggle_mode(self) -> str:
        old_mode = self._mode
        if self._current_tracker().active:
            self.stop_tracking()
        current_index = MODE_ORDER.index(self._mode)
        self._mode = MODE_ORDER[(current_index + 1) % len(MODE_ORDER)]
        self._current_tracker().reset_session()
        self._status_message = (
            f"Mode switched from {display_mode(old_mode)} to {display_mode(self._mode)}. "
            f"{mode_summary(self._mode)}"
        )
        return self._status_message

    def start_tracking(self) -> str:
        self._status_message = self._current_tracker().start_tracking()
        return self._status_message

    def stop_tracking(self) -> str:
        self._status_message = self._current_tracker().stop_tracking()
        return self._status_message

    def cleanup_for_exit(self) -> str:
        self._status_message = self._current_tracker().cleanup_for_exit()
        return self._status_message

    def snapshot(self, status_message: str = "") -> Snapshot:
        if status_message:
            self._status_message = status_message
        tracker = self._current_tracker()
        if tracker.active:
            tracker.update()
            if tracker.status_message:
                self._status_message = tracker.status_message
        return Snapshot(
            active=tracker.active,
            game_running=self._is_game_running(),
            mode=self._mode,
            state=tracker.copy_state(),
            recent_events=list(tracker.recent_events),
            status_message=self._status_message,
            game_dir=str(self.game_dir),
            source_kind=tracker.source_kind(),
            source_path=tracker.source_path(),
        )

    def _is_game_running(self) -> bool:
        try:
            result = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq Buckshot Roulette.exe"],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return False
        return "Buckshot Roulette.exe" in result.stdout

    def _current_tracker(self) -> MultiplayerMode | SingleplayerMode:
        return self._trackers[self._mode]

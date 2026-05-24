from __future__ import annotations

from pathlib import Path

from textual.app import App, ComposeResult
from textual.containers import Container, Horizontal
from textual.widgets import Footer, Header, RichLog, Static

from .manager import Manager
from .state import Snapshot, display_mode


class BuckshotTrackerApp(App[None]):
    CSS = """
    Screen {
        layout: vertical;
    }

    #summary {
        height: 14;
        margin: 1 1 0 1;
    }

    .panel {
        border: round $accent;
        padding: 0 1;
    }

    .card {
        width: 1fr;
        height: 8;
        margin-right: 1;
    }

    #events {
        height: 1fr;
        margin: 1;
    }

    #status {
        height: 3;
        margin: 0 1 1 1;
    }
    """

    BINDINGS = [
        ("s", "start_tracking", "Start"),
        ("x", "stop_tracking", "Stop"),
        ("m", "toggle_mode", "Mode"),
        ("r", "refresh_snapshot", "Refresh"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, project_root: Path) -> None:
        super().__init__()
        self.manager = Manager(project_root)
        self._last_status = "Ready."

    def compose(self) -> ComposeResult:
        yield Header()
        with Container(id="summary"):
            with Horizontal():
                yield Static("", id="overview", classes="panel card")
                yield Static("", id="counts", classes="panel card")
                yield Static("", id="hint", classes="panel card")
        yield RichLog(id="events", wrap=True, highlight=True)
        yield Static("", id="status", classes="panel")
        yield Footer()

    def on_mount(self) -> None:
        self.title = "Buckshot Tracker"
        self.sub_title = "MP modless, SP temporary hook"
        self.set_interval(0.5, self.refresh_snapshot)
        self.refresh_snapshot()

    def action_start_tracking(self) -> None:
        try:
            self._last_status = self.manager.start_tracking()
        except Exception as exc:  # pragma: no cover - surfaced in UI
            self._last_status = f"Start failed: {exc}"
        self.refresh_snapshot()

    def action_stop_tracking(self) -> None:
        try:
            self._last_status = self.manager.stop_tracking()
        except Exception as exc:  # pragma: no cover - surfaced in UI
            self._last_status = f"Stop failed: {exc}"
        self.refresh_snapshot()

    def action_refresh_snapshot(self) -> None:
        self.refresh_snapshot()

    def action_toggle_mode(self) -> None:
        try:
            self._last_status = self.manager.toggle_mode()
        except Exception as exc:  # pragma: no cover - surfaced in UI
            self._last_status = f"Mode switch failed: {exc}"
        self.refresh_snapshot()

    def action_quit(self) -> None:
        try:
            self._last_status = self.manager.cleanup_for_exit()
        except Exception as exc:  # pragma: no cover - surfaced in UI
            self._last_status = f"Cleanup failed: {exc}"
        self.exit()

    def refresh_snapshot(self) -> None:
        snapshot = self.manager.snapshot(self._last_status)
        self._render_snapshot(snapshot)

    def _render_snapshot(self, snapshot: Snapshot) -> None:
        overview = self.query_one("#overview", Static)
        counts = self.query_one("#counts", Static)
        hint = self.query_one("#hint", Static)
        status = self.query_one("#status", Static)
        events = self.query_one(RichLog)

        active_text = "yes" if snapshot.active else "no"
        running_text = "yes" if snapshot.game_running else "no"
        overview.update(
            "\n".join(
                [
                    "[b]Tracker[/b]",
                    f"Mode: {display_mode(snapshot.mode)}",
                    f"Active: {active_text}",
                    f"Game running: {running_text}",
                    f"Round: {snapshot.state.round_index}",
                    f"Epoch: {snapshot.state.sequence_epoch}",
                    f"User: {snapshot.state.local_user_name or '-'}",
                ]
            )
        )

        counts.update(
            "\n".join(
                [
                    "[b]Shell Counts[/b]",
                    f"Live:  {snapshot.state.remaining_live}",
                    f"Blank: {snapshot.state.remaining_blank}",
                    f"Total: {snapshot.state.remaining_total}",
                ]
            )
        )

        phone_hint = snapshot.state.phone_hint or {}
        hint.update(
            "\n".join(
                [
                    "[b]Knowledge[/b]",
                    phone_hint.status if phone_hint else "No active burner phone hint.",
                    f"Current shell: {snapshot.state.current_shell_known or 'unknown'}",
                    f"Reason: {snapshot.state.current_shell_reason or '-'}",
                ]
            )
        )

        status.update(
            "\n".join(
                [
                    "[b]Status[/b]",
                    snapshot.status_message,
                    f"Game dir: {snapshot.game_dir}",
                    f"Source ({snapshot.source_kind}): {snapshot.source_path}",
                    "Keys: s=start  x=stop  m=mode  r=refresh  q=quit",
                ]
            )
        )

        events.clear()
        for line in snapshot.recent_events[-20:]:
            events.write(line)

from __future__ import annotations

from pathlib import Path

from .app import BuckshotTrackerApp


def run() -> None:
    project_root = Path(__file__).resolve().parents[2]
    app = BuckshotTrackerApp(project_root)
    app.run()

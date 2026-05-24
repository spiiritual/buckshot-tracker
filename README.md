# Buckshot Tracker

Terminal UI for Buckshot Roulette that tracks game information like current shell, cell phone hints, inverter usage, etc. It has both
singleplayer and multiplayer compatibility. Singleplayer has been thoroughly tested, but multiplayer has not.

The tracker only keeps track of information that you should already know. It does not tell you the distribution of bullets in the barrel.
It does not tell you the cell phone hints or magnifying glass results that other players have seen. It is designed to take the annoying part of the game
(memorization) out of the equation, and to let you focus on the fun part (deduction and risk-taking).

## Run It

Install uv, then run:

```powershell
uv sync
uv run buckshot-tracker
```

## Controls

- `s` starts tracking in the current mode
- `x` stops tracking
- `m` switches between `multiplayer` and `singleplayer`
- `r` refreshes the dashboard
- `q` quits and runs cleanup

## Mode Notes

`multiplayer`

- reads `Buckshot Roulette\logs\godot.log`
- never writes to the game folder
- ignores hidden chamber info from the raw log when that would reveal more than the UI should

`singleplayer`

- writes a temporary `override.cfg` and `mods\buckshot_tracker_sp.gd` into the Buckshot Roulette install only while tracking is active
- removes those files, or restores the originals, when you stop tracking or quit the app
- if the game was already open before you pressed `s`, restart the game so the temporary listener can load
- writes its event log under `AppData\Roaming\Godot\app_userdata\Buckshot Roulette\`


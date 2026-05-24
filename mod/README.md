# Buckshot Tracker Mod Files

This folder now only contains the active singleplayer listener template used by the Python app.

## Active file

- [buckshot_tracker_sp.gd](C:\Users\andrew\Documents\buckshit\mod\buckshot_tracker_sp.gd)

The app copies that script into the game's `mods` folder only while singleplayer tracking is active, and it writes a temporary `override.cfg` at runtime instead of relying on a committed template file.

## What the listener watches

- `res://scripts/ShellSpawner.gd`
- `res://scripts/ShotgunShooting.gd`
- `res://scripts/RoundManager.gd`
- `res://scripts/ItemInteraction.gd`
- `res://scripts/DealerIntelligence.gd`
- `res://scripts/BurnerPhone.gd`

## Event log

The listener writes JSONL events to `user://buckshot_sp_events_<timestamp>.jsonl`.

Important event types:

- `listener_started`
- `round_changed`
- `sequence_loaded`
- `item_used`
- `chamber_revealed`
- `shot_fired`
- `shell_consumed_by_shot`
- `shell_ejected`
- `shell_ejected_by_beer`
- `shell_advanced`
- `chamber_state_changed`
- `burner_phone_hint`

`chamber_state_changed` is now emitted only for explicit inverter-driven chamber flips and includes `caused_by: "inverter"`.

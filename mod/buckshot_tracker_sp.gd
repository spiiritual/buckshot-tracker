extends Node

const SHELL_SPAWNER_SCRIPT := "res://scripts/ShellSpawner.gd"
const SHOTGUN_SCRIPT := "res://scripts/ShotgunShooting.gd"
const ROUND_MANAGER_SCRIPT := "res://scripts/RoundManager.gd"
const ITEM_INTERACTION_SCRIPT := "res://scripts/ItemInteraction.gd"
const DEALER_AI_SCRIPT := "res://scripts/DealerIntelligence.gd"
const BURNER_PHONE_SCRIPT := "res://scripts/BurnerPhone.gd"

var shell_spawner: Node = null
var shotgun: Node = null
var round_manager: Node = null
var item_interaction: Node = null
var dealer_ai: Node = null
var burner_phone: Node = null
var dialogue_text_node: Node = null

var scan_cooldown := 0.0
var tick := 0

var log_path := ""
var last_sequence: Array = []
var last_round := -1
var last_live_playing := false
var last_blank_playing := false
var last_item_animation := ""
var last_item_animation_playing := false
var last_shells_ejected := -1

var pending_shot: Dictionary = {}
var pending_item_name := ""
var pending_phone_capture := false
var pending_phone_tick := -1
var pending_phone_previous_text := ""
var pending_phone_sequence_size := -1

func _ready() -> void:
	log_path = "user://buckshot_sp_events_%s.jsonl" % str(int(Time.get_unix_time_from_system()))
	_write_event("listener_started", {
		"log_path": log_path,
		"absolute_log_path": ProjectSettings.globalize_path(log_path),
		"user_data_dir": OS.get_user_data_dir(),
	})
	set_process(true)

func _process(delta: float) -> void:
	tick += 1
	scan_cooldown -= delta
	if scan_cooldown <= 0.0 or !_has_targets():
		scan_cooldown = 1.0
		_find_targets()
	if !_has_targets():
		return

	_track_round()
	_track_item_animations()
	_track_audio_edges()
	_track_sequence()
	_track_phone_hint()

func _has_targets() -> bool:
	return (
		is_instance_valid(shell_spawner)
		and is_instance_valid(shotgun)
		and is_instance_valid(round_manager)
		and is_instance_valid(item_interaction)
	)

func _find_targets() -> void:
	shell_spawner = null
	shotgun = null
	round_manager = null
	item_interaction = null
	dealer_ai = null
	burner_phone = null
	dialogue_text_node = null
	_scan_node(get_tree().root)

func _scan_node(node: Node) -> void:
	if _matches_script(node, SHELL_SPAWNER_SCRIPT):
		shell_spawner = node
	elif _matches_script(node, SHOTGUN_SCRIPT):
		shotgun = node
	elif _matches_script(node, ROUND_MANAGER_SCRIPT):
		round_manager = node
	elif _matches_script(node, ITEM_INTERACTION_SCRIPT):
		item_interaction = node
	elif _matches_script(node, DEALER_AI_SCRIPT):
		dealer_ai = node
	elif _matches_script(node, BURNER_PHONE_SCRIPT):
		burner_phone = node
	elif dialogue_text_node == null and str(node.name).to_lower() == "dialogue text":
		dialogue_text_node = node

	for child in node.get_children():
		if child is Node:
			_scan_node(child)

func _matches_script(node: Node, resource_path: String) -> bool:
	if !is_instance_valid(node):
		return false
	var script_resource = node.get_script()
	if script_resource == null:
		return false
	return script_resource.resource_path == resource_path

func _track_round() -> void:
	if !is_instance_valid(round_manager):
		return
	if round_manager.currentRound != last_round:
		last_round = round_manager.currentRound
		_write_event("round_changed", {
			"round_index": last_round,
		})

func _track_item_animations() -> void:
	if !is_instance_valid(item_interaction):
		return
	var animator: AnimationPlayer = item_interaction.animator_playerHands
	if animator == null:
		return

	var animation_playing := animator.is_playing()
	var animation_name := animator.current_animation if animation_playing else ""
	if animation_playing and (animation_name != last_item_animation or !last_item_animation_playing):
		match animation_name:
			"player use beer":
				pending_item_name = "beer"
				_write_event("item_used", {"item": "beer"})
			"player use magnifier":
				_write_event("item_used", {"item": "magnifying glass"})
				_emit_chamber_revealed("magnifying glass")
			"player use handsaw":
				_write_event("item_used", {"item": "handsaw"})
			"player use inverter":
				pending_item_name = "inverter"
				_write_event("item_used", {"item": "inverter"})
			"player use burner phone":
				pending_phone_capture = true
				pending_phone_tick = tick
				pending_phone_previous_text = _current_dialogue_text().to_lower()
				pending_phone_sequence_size = shell_spawner.sequenceArray.size() if is_instance_valid(shell_spawner) else -1
				_write_event("item_used", {"item": "burner phone"})

	last_item_animation = animation_name
	last_item_animation_playing = animation_playing

func _emit_chamber_revealed(source: String) -> void:
	if !is_instance_valid(shell_spawner):
		return
	if shell_spawner.sequenceArray.is_empty():
		return
	_write_event("chamber_revealed", {
		"source": source,
		"shell": shell_spawner.sequenceArray[0],
	})

func _track_audio_edges() -> void:
	if !is_instance_valid(shotgun):
		return

	var live_now: bool = shotgun.speaker_live != null and shotgun.speaker_live.playing
	var blank_now: bool = shotgun.speaker_blank != null and shotgun.speaker_blank.playing

	if live_now and !last_live_playing:
		pending_shot = {
			"kind": "live",
			"tick": tick,
			"target": shotgun.whoshot,
		}
		_write_event("shot_fired", pending_shot)

	if blank_now and !last_blank_playing:
		pending_shot = {
			"kind": "blank",
			"tick": tick,
			"target": shotgun.whoshot,
		}
		_write_event("shot_fired", pending_shot)

	last_live_playing = live_now
	last_blank_playing = blank_now

func _track_sequence() -> void:
	if !is_instance_valid(shell_spawner):
		return

	var current_sequence: Array = shell_spawner.sequenceArray.duplicate()
	_track_shell_eject_stat()

	if last_sequence.is_empty() and !current_sequence.is_empty():
		_write_event("sequence_loaded", {
			"sequence": current_sequence,
		})
		last_sequence = current_sequence
		return

	if current_sequence == last_sequence:
		return

	if current_sequence.size() > last_sequence.size():
		_write_event("sequence_loaded", {
			"sequence": current_sequence,
			"before": last_sequence,
			"after": current_sequence,
		})
	elif current_sequence.size() < last_sequence.size():
		var removed_shell = null
		if !last_sequence.is_empty():
			removed_shell = last_sequence[0]

		var event_name := "shell_advanced"
		var payload := {
			"removed_shell": removed_shell,
			"before": last_sequence,
			"after": current_sequence,
		}

		if !pending_shot.is_empty() and tick - int(pending_shot.get("tick", tick)) <= 240:
			event_name = "shell_consumed_by_shot"
			payload["shot_kind"] = pending_shot.get("kind", "")
			payload["target"] = pending_shot.get("target", "")
			pending_shot = {}
		elif pending_item_name == "beer":
			event_name = "shell_ejected_by_beer"
			payload["item"] = "beer"
			pending_item_name = ""
		elif last_shells_ejected != -1:
			event_name = "shell_ejected"
			pending_item_name = ""

		_write_event(event_name, payload)
	elif current_sequence.size() == last_sequence.size():
		var flipped := false
		if !current_sequence.is_empty():
			flipped = current_sequence[0] != last_sequence[0]

		if flipped:
			var inferred_inverter := pending_item_name == "inverter" or _only_first_shell_changed(last_sequence, current_sequence)
			if inferred_inverter:
				if pending_item_name != "inverter":
					_write_event("item_used", {
						"item": "inverter",
						"source": "inferred_sequence_flip",
					})
				_write_event("chamber_state_changed", {
					"before_shell": last_sequence[0],
					"after_shell": current_sequence[0],
					"before": last_sequence,
					"after": current_sequence,
					"caused_by": "inverter",
					"detection": "item_animation" if pending_item_name == "inverter" else "sequence_flip",
				})
			else:
				_write_event("sequence_reordered", {
					"before": last_sequence,
					"after": current_sequence,
				})
			pending_item_name = ""
		else:
			_write_event("sequence_changed", {
				"before": last_sequence,
				"after": current_sequence,
			})

	last_sequence = current_sequence

func _only_first_shell_changed(before: Array, after: Array) -> bool:
	if before.size() != after.size():
		return false
	if before.is_empty():
		return false
	for i in range(1, before.size()):
		if before[i] != after[i]:
			return false
	return before[0] != after[0]

func _track_shell_eject_stat() -> void:
	if !is_instance_valid(round_manager) or round_manager.playerData == null:
		return
	if last_shells_ejected == -1:
		last_shells_ejected = round_manager.playerData.stat_shellsEjected
	else:
		last_shells_ejected = round_manager.playerData.stat_shellsEjected

func _track_phone_hint() -> void:
	if !pending_phone_capture:
		return
	if tick - pending_phone_tick > 900:
		pending_phone_capture = false
		pending_phone_previous_text = ""
		pending_phone_sequence_size = -1
		_write_event("burner_phone_hint", {
			"index": -1,
			"shell": "",
			"reason": "timeout",
		})
		return

	var parsed := _parse_burner_phone_dialogue()
	if !bool(parsed.get("matched", false)):
		return

	pending_phone_capture = false
	pending_phone_previous_text = ""
	pending_phone_sequence_size = -1
	_write_event("burner_phone_hint", {
		"index": int(parsed.get("index", -1)),
		"shell": str(parsed.get("shell", "")),
	})

func _parse_burner_phone_dialogue() -> Dictionary:
	var texts: Array[String] = []
	if is_instance_valid(dialogue_text_node):
		_collect_text_values(dialogue_text_node, texts)
	if texts.is_empty() and is_instance_valid(burner_phone) and burner_phone.dia != null:
		_collect_text_values(burner_phone.dia, texts)
	if texts.is_empty():
		return {"matched": false}

	var combined := "\n".join(texts).to_lower()
	if combined.strip_edges() == "" or combined == pending_phone_previous_text:
		return {"matched": false}
	if combined.find("unfortunate") != -1:
		return {"matched": true, "index": -1, "shell": ""}

	var shell := ""
	if combined.find("live") != -1:
		shell = "live"
	elif combined.find("blank") != -1:
		shell = "blank"

	var index := _parse_phone_index(combined)
	if shell == "" or index == -1:
		return {"matched": false}
	if pending_phone_sequence_size > 0 and index > pending_phone_sequence_size:
		return {"matched": false}

	return {
		"matched": true,
		"index": index,
		"shell": shell,
	}

func _current_dialogue_text() -> String:
	var texts: Array[String] = []
	if is_instance_valid(dialogue_text_node):
		_collect_text_values(dialogue_text_node, texts)
	if texts.is_empty() and is_instance_valid(burner_phone) and burner_phone.dia != null:
		_collect_text_values(burner_phone.dia, texts)
	return "\n".join(texts)

func _collect_text_values(node: Node, texts: Array[String]) -> void:
	for property_info in node.get_property_list():
		var property_name = str(property_info.get("name", ""))
		if property_name == "text":
			var value = node.get("text")
			if typeof(value) == TYPE_STRING:
				var stripped = str(value).strip_edges()
				if stripped != "":
					texts.append(stripped)
			break

	for child in node.get_children():
		if child is Node:
			_collect_text_values(child, texts)

func _parse_phone_index(text: String) -> int:
	if text.find("2nd") != -1 or text.find("second") != -1:
		return 2
	if text.find("3rd") != -1 or text.find("third") != -1:
		return 3
	if text.find("4th") != -1 or text.find("fourth") != -1:
		return 4
	if text.find("5th") != -1 or text.find("fifth") != -1:
		return 5
	if text.find("6th") != -1 or text.find("sixth") != -1:
		return 6
	if text.find("7th") != -1 or text.find("seventh") != -1:
		return 7
	return -1

func _write_event(event_name: String, payload: Dictionary) -> void:
	var event := {
		"time_unix": Time.get_unix_time_from_system(),
		"tick": tick,
		"event": event_name,
		"payload": payload,
	}
	var file := FileAccess.open(log_path, FileAccess.READ_WRITE)
	if file == null:
		file = FileAccess.open(log_path, FileAccess.WRITE_READ)
	if file == null:
		push_warning("BuckshotTrackerSP could not open log file: %s" % log_path)
		return
	file.seek_end()
	file.store_line(JSON.stringify(event))
	file.close()

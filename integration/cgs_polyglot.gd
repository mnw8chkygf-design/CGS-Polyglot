extends Node
# Original in-game module, Godot 2.1 / City Game Studio. MIT license.

const SETTINGS = "user://cgs-polyglot/settings.cfg"
var enabled = false
var module_enabled = true
var target_language = "ru"
var language_codes = ["ru", "en", "fr", "es", "de", "pt", "it", "nl", "ja", "zh_CN", "pl", "pt_BR", "tr", "ko", "cs", "uk", "th"]
var ui_catalog = {}
var ui_sources = {}
var ui_language_names = {}
var ui_locale = ""
var ui_stats = {}
var ui_refreshing = false
var content_font = null
var resource_locale = ""
var mod_card_ref = null
var mod_switch_ref = null
var mode = "offline"
var busy = false
var worker_pid = -1
var job_path = ""
var messages = {}
var translated_values = {}
var translation = null
var tick = 0.0
var refresh_time = 0.0
var cfg = ConfigFile.new()
var layer
var entry_button
var panel
var language_choice
var mode_choice
var status_label
var stats_label
var preview_label
var privacy_label
var progress
var font
var small_font
var last_status = ""
var applied_fingerprint = ""
var stall_time = 0.0

func _absolute(path):
	if path.begins_with("user://"):
		return OS.get_data_dir() + "/" + path.substr(7, path.length() - 7)
	return Globals.globalize_path(path)

func _ready():
	set_pause_mode(2)
	var directory = Directory.new()
	directory.make_dir_recursive("user://cgs-polyglot")
	_load_ui_catalog()
	ui_locale = _game_ui_locale()
	cfg.load(SETTINGS)
	enabled = cfg.get_value("translation", "enabled", false)
	module_enabled = cfg.get_value("translation", "module_enabled", true)
	target_language = cfg.get_value("translation", "language", ui_locale)
	if not target_language in language_codes: target_language = "en"
	mode = cfg.get_value("translation", "mode", _edition())
	var model_file = File.new()
	if mode == "offline" and (_edition() == "online" or not model_file.file_exists("res://Polyglot/models/m2m100-int8/model.bin")):
		mode = "online"
	font = DynamicFont.new()
	font.set_font_data(load("res://fonts/cyrillic-normal.ttf"))
	font.set_size(20)
	small_font = DynamicFont.new()
	small_font.set_font_data(load("res://fonts/cyrillic-normal.ttf"))
	small_font.set_size(15)
	_build_ui()
	_refresh_ui(true)
	set_process(true)
	if enabled and module_enabled:
		_load_previous()
		call_deferred("_start_translation")
	if not module_enabled: entry_button.hide()
	_save_diagnostic("ready")

func _edition():
	var f = File.new()
	if f.open("res://Polyglot/edition.txt", File.READ) == OK:
		var value = f.get_as_text().strip_edges()
		f.close()
		if value == "online":
			return "online"
	return "offline"

func _add_label(parent, text, small = false):
	var label = Label.new()
	label.set_text(_ui(text))
	label.set_meta("_pg_ui_small", small)
	label.set_autowrap(true)
	label.set_custom_minimum_size(Vector2(0, 30))
	if small:
		label.add_font_override("font", small_font)
	else:
		label.add_font_override("font", font)
	parent.add_child(label)
	return label

func _build_ui():
	layer = CanvasLayer.new()
	layer.set_name("CGSPolyglotUI")
	layer.set_layer(100)
	add_child(layer)
	entry_button = Button.new()
	entry_button.set_name("TranslationMenuButton")
	entry_button.set_text(_ui("Перевод модов"))
	entry_button.add_font_override("font", font)
	entry_button.set_size(Vector2(244, 44))
	entry_button.connect("pressed", self, "_open_panel")
	layer.add_child(entry_button)
	panel = PopupPanel.new()
	panel.set_name("TranslationPanel")
	panel.set_exclusive(false)
	panel.set_custom_minimum_size(Vector2(730, 620))
	layer.add_child(panel)
	var box = VBoxContainer.new()
	box.set_pos(Vector2(24, 20))
	box.set_size(Vector2(682, 580))
	box.add_constant_override("separation", 11)
	panel.add_child(box)
	_add_label(box, "CGS Polyglot — перевод модов")
	_add_label(box, "Выберите язык: переводы применятся автоматически.", true)
	var language_row = HBoxContainer.new()
	box.add_child(language_row)
	var language_label = _add_label(language_row, "Язык модов")
	language_label.set_custom_minimum_size(Vector2(225, 34))
	language_choice = OptionButton.new()
	language_choice.set_name("LanguageChoice")
	language_choice.add_item(_ui("Оригинал — без автоперевода"), 0)
	for i in range(language_codes.size()):
		language_choice.add_item(_language_name(i), i + 1)
	language_choice.add_font_override("font", font)
	var popup_theme = Theme.new()
	popup_theme.set_font("font", "PopupMenu", font)
	language_choice.set_theme(popup_theme)
	language_choice.set_custom_minimum_size(Vector2(420, 36))
	language_choice.select(0)
	if enabled:
		language_choice.select(language_codes.find(target_language) + 1)
	language_choice.connect("item_selected", self, "_language_selected")
	language_row.add_child(language_choice)
	var mode_row = HBoxContainer.new()
	box.add_child(mode_row)
	var mode_label = _add_label(mode_row, "Способ перевода")
	mode_label.set_custom_minimum_size(Vector2(225, 34))
	mode_choice = OptionButton.new()
	mode_choice.set_name("ModeChoice")
	mode_choice.add_item(_ui("Офлайн — на вашем ПК"), 0)
	mode_choice.add_item(_ui("Онлайн — MyMemory"), 1)
	var model_file = File.new()
	if _edition() == "online" or not model_file.file_exists("res://Polyglot/models/m2m100-int8/model.bin"):
		mode_choice.set_item_disabled(0, true)
	mode_choice.add_font_override("font", font)
	mode_choice.set_theme(popup_theme)
	mode_choice.set_custom_minimum_size(Vector2(420, 36))
	mode_choice.select(0)
	if mode == "online":
		mode_choice.select(1)
	mode_choice.connect("item_selected", self, "_mode_selected")
	mode_row.add_child(mode_choice)
	privacy_label = _add_label(box, "", true)
	privacy_label.set_custom_minimum_size(Vector2(0, 62))
	_update_privacy()
	progress = ProgressBar.new()
	progress.set_custom_minimum_size(Vector2(0, 22))
	progress.set_max(100)
	progress.set_value(0)
	box.add_child(progress)
	status_label = _add_label(box, "Выберите язык, чтобы включить перевод.")
	status_label.set_custom_minimum_size(Vector2(0, 56))
	stats_label = _add_label(box, "Готовые переводы авторов сохраняются.", true)
	preview_label = _add_label(box, "", true)
	preview_label.set_name("TranslationPreview")
	preview_label.set_custom_minimum_size(Vector2(0, 75))
	var buttons = HBoxContainer.new()
	box.add_child(buttons)
	var update_button = Button.new()
	update_button.set_text(_ui("Обновить перевод"))
	update_button.add_font_override("font", font)
	update_button.connect("pressed", self, "_start_translation")
	buttons.add_child(update_button)
	var stop_button = Button.new()
	stop_button.set_text(_ui("Остановить"))
	stop_button.add_font_override("font", font)
	stop_button.connect("pressed", self, "_cancel")
	buttons.add_child(stop_button)
	var help_button = Button.new()
	help_button.set_text(_t("help"))
	help_button.add_font_override("font", font)
	help_button.connect("pressed", self, "_open_help")
	buttons.add_child(help_button)
	var close_button = Button.new()
	close_button.set_text(_ui("Закрыть"))
	close_button.add_font_override("font", font)
	close_button.connect("pressed", panel, "hide")
	buttons.add_child(close_button)
	_layout()

func _layout():
	var size = get_viewport().get_visible_rect().size
	entry_button.set_pos(Vector2(max(12, size.x - 265), 18))

func _open_panel():
	panel.popup_centered(Vector2(730, 620))
	if not module_enabled: status_label.set_text(_ui("Мод выключен в списке модов."))

func _open_help():
	var name = "README-EN.txt"
	if _is_ru(): name = "README-RU.txt"
	OS.shell_open(_absolute("res://Polyglot/" + name))

func _save_settings():
	cfg.set_value("translation", "module_enabled", module_enabled)
	cfg.set_value("translation", "enabled", enabled)
	cfg.set_value("translation", "mode", mode)
	cfg.set_value("translation", "language", target_language)
	cfg.save(SETTINGS)

func _language_selected(index):
	if ui_refreshing: return
	_cancel()
	_remove_translation()
	enabled = index > 0
	if enabled:
		target_language = language_codes[index - 1]
	_save_settings()
	if enabled and module_enabled:
		_load_previous()
		_start_translation()
	else:
		_cancel()
		_remove_translation()
		status_label.set_text(_ui("Автоперевод выключен. Переоткройте игровые окна, чтобы обновить тексты."))
		progress.set_value(0)
	_save_diagnostic("language_selected")

func _mode_selected(index):
	if ui_refreshing: return
	_cancel()
	mode = "offline"
	if index == 1:
		mode = "online"
	_remove_translation()
	_update_privacy()
	_save_settings()
	if enabled and module_enabled:
		_load_previous()
		_start_translation()
	_save_diagnostic("mode_selected")

func _update_privacy():
	if mode == "online":
		privacy_label.set_text(_ui("MyMemory / Translated: тексты модов отправляются онлайн-сервису. Без ключей и регистрации. Лимит сервиса — 5000 символов в сутки на IP; доступность зависит от сервиса."))
	else:
		privacy_label.set_text(_ui("Перевод выполняется на вашем ПК. Тексты никуда не отправляются. Интернет и ключи не нужны. Для этого режима установите офлайн-версию мода."))

func _load_previous():
	var path = cfg.get_value("cache", mode + "-" + target_language, "")
	if path != "":
		_apply_response(path)

func _start_translation():
	if not enabled or not module_enabled:
		status_label.set_text(_ui("Сначала выберите язык перевода."))
		return
	if busy:
		return
	var worker = _absolute("res://Polyglot/CGS-Polyglot-Worker.exe")
	var f = File.new()
	if not f.file_exists(worker):
		status_label.set_text(_ui("Не найден компонент перевода. Переустановите мод."))
		return
	if mode == "offline" and not f.file_exists("res://Polyglot/models/m2m100-int8/model.bin"):
		status_label.set_text(_ui("Для офлайн-режима нужна офлайн-версия мода. Сейчас можно выбрать онлайн."))
		return
	job_path = "user://cgs-polyglot/job-" + str(OS.get_unix_time()) + "-" + str(OS.get_ticks_msec())
	var directory = Directory.new()
	directory.make_dir_recursive(job_path)
	var request_path = job_path + "/request.json"
	var request = {"mode": mode, "language": target_language, "mod_ids": _active_mod_ids(), "ui_language": "ru" if _is_ru() else "en"}
	if f.open(request_path, File.WRITE) != OK:
		status_label.set_text(_ui("Не удалось сохранить запрос перевода."))
		return
	f.store_string(request.to_json())
	f.close()
	var arguments = StringArray()
	arguments.append("--request")
	arguments.append(_absolute(request_path))
	worker_pid = OS.execute(worker, arguments, false)
	if worker_pid < 0:
		status_label.set_text(_ui("Не удалось запустить компонент перевода."))
		return
	busy = true
	last_status = ""
	stall_time = 0.0
	refresh_time = 0.0
	status_label.set_text(_ui("Читаю установленные моды…"))
	progress.set_value(0)
	_save_diagnostic("job_started")

func _read_json(path):
	var f = File.new()
	if f.open(path, File.READ) != OK:
		return null
	var text = f.get_as_text()
	f.close()
	var data = {}
	if data.parse_json(text) != OK:
		return null
	return data

func _poll():
	var info = _read_json(job_path + "/status.json")
	if info == null or not info.has("state"):
		return
	var serialized = info.to_json()
	if serialized != last_status:
		stall_time = 0.0
		last_status = serialized
	if info.has("message") and typeof(info["message"]) == TYPE_STRING:
		status_label.set_text(_status_text(info["message"], info["state"]))
	if info.has("total") and info.has("done") and info["total"] > 0:
		progress.set_value(min(100, 100.0 * info["done"] / info["total"]))
	var state = info["state"]
	if state == "done" or state == "partial":
		busy = false
		worker_pid = -1
		var response = job_path + "/response.json"
		if enabled and module_enabled and _apply_response(response):
			cfg.set_value("cache", mode + "-" + target_language, response)
			_save_settings()
		_save_diagnostic("job_" + state)
	elif state == "error" or state == "cancelled":
		busy = false
		worker_pid = -1
		refresh_time = -90.0
		_save_diagnostic("job_" + state)

func _apply_response(path):
	var data = _read_json(path)
	if not module_enabled or data == null or not data.has("messages") or not data.has("mode") or data["mode"] != mode or not data.has("language") or data["language"] != target_language:
		return false
	if typeof(data["messages"]) != TYPE_DICTIONARY:
		return false
	for key in data["messages"]:
		if typeof(key) != TYPE_STRING or typeof(data["messages"][key]) != TYPE_STRING:
			return false
	if data["messages"].size() == 0 and data.has("partial") and data["partial"]:
		return false
	_remove_translation()
	messages = data["messages"]
	translated_values = {}
	for key in messages: translated_values[messages[key]] = true
	translation = Translation.new()
	resource_locale = TranslationServer.get_locale()
	translation.set_locale(resource_locale)
	for key in messages:
		translation.add_message(key, messages[key])
	TranslationServer.add_translation(translation)
	content_font = _content_font()
	applied_fingerprint = data["fingerprint"] if data.has("fingerprint") else ""
	_refresh_tree(get_tree().get_root(), false)
	if data.has("stats") and typeof(data["stats"]) == TYPE_DICTIONARY:
		ui_stats = data["stats"]
		_render_stats()
	var preview = []
	for key in ["2D Sprite Rendering", "Ray Tracing", "Inventory System"]:
		if messages.has(key):
			preview.append(key + " : " + messages[key])
	var preview_text = ""
	for line in preview:
		if preview_text != "":
			preview_text += "\n"
		preview_text += line
	preview_label.set_text(preview_text)
	var example_font = _content_font()
	example_font.set_size(15)
	preview_label.add_font_override("font", example_font)
	progress.set_value(100)
	return true

func _cancel():
	if busy:
		var f = File.new()
		if f.open(job_path + "/cancel", File.WRITE) == OK:
			f.store_string("cancel")
			f.close()
		if status_label != null:
			status_label.set_text(_ui("Перевод остановлен. Уже готовые переводы сохранены."))
	busy = false
	worker_pid = -1

func _remove_translation():
	if translation != null:
		TranslationServer.remove_translation(translation)
	translation = null
	_refresh_tree(get_tree().get_root(), true)
	messages = {}
	translated_values = {}
	preview_label.set_text(_ui(""))

func _refresh_tree(node, restore):
	if node == layer or node.get_name() == "CGSPolyglotModCard":
		return
	if node.is_type("Label") or node.is_type("Button"):
		_update_text(node, "text", restore)
	elif node.is_type("RichTextLabel"):
		_update_text(node, "bbcode", restore)
	if node.is_type("OptionButton") or node.is_type("ItemList") or node.is_type("PopupMenu"):
		_update_items(node, restore)
	for child in node.get_children():
		_refresh_tree(child, restore)

func _update_text(node, property, restore):
	if restore: _restore_font(node)
	var current = ""
	if property == "bbcode":
		current = node.get_bbcode()
	else:
		current = node.get_text()
	if not restore and translated_values.has(current): _apply_font(node)
	if node.has_meta("_cgs_pg_original"):
		var original = node.get_meta("_cgs_pg_original")
		var translated = node.get_meta("_cgs_pg_translated")
		if current == translated:
			if restore:
				if property == "bbcode":
					node.set_bbcode(original)
				else:
					node.set_text(original)
				_restore_font(node)
				node.set_meta("_cgs_pg_original", null)
				node.set_meta("_cgs_pg_translated", null)
			return
		else:
			node.set_meta("_cgs_pg_original", null)
			node.set_meta("_cgs_pg_translated", null)
	if not restore and messages.has(current) and messages[current] != current:
		_apply_font(node)
		node.set_meta("_cgs_pg_original", current)
		node.set_meta("_cgs_pg_translated", messages[current])
		if property == "bbcode":
			node.set_bbcode(messages[current])
		else:
			node.set_text(messages[current])

func _update_items(node, restore):
	var previous = {}
	if node.has_meta("_cgs_pg_items"):
		previous = node.get_meta("_cgs_pg_items")
	for i in range(node.get_item_count()):
		var current = node.get_item_text(i)
		if not restore and translated_values.has(current): _apply_font(node)
		if previous.has(i):
			if current == previous[i][1]:
				if restore:
					node.set_item_text(i, previous[i][0])
					previous.erase(i)
				continue
			previous.erase(i)
		if not restore and messages.has(current) and messages[current] != current:
			_apply_font(node)
			previous[i] = [current, messages[current]]
			node.set_item_text(i, messages[current])
	if restore: _restore_font(node)
	node.set_meta("_cgs_pg_items", previous)

func _process(delta):
	tick += delta
	refresh_time += delta
	if tick < 0.5:
		return
	tick = 0.0
	_refresh_ui()
	_layout()
	_sync_mod_card()
	if busy:
		stall_time += 0.5
		_poll()
		if stall_time > 300:
			_cancel()
			refresh_time = -90.0
			status_label.set_text(_ui("Компонент перевода не отвечает. Повторите перевод или переустановите мод."))
	if enabled and module_enabled and translation != null and resource_locale != TranslationServer.get_locale():
		TranslationServer.remove_translation(translation)
		resource_locale = TranslationServer.get_locale()
		translation.set_locale(resource_locale)
		TranslationServer.add_translation(translation)
	if enabled and module_enabled and messages.size() > 0:
		_refresh_tree(get_tree().get_root(), false)
	if enabled and module_enabled and not busy and refresh_time > 30:
		_start_translation()

func _exit_tree():
	_cancel()

func _save_diagnostic(event):
	# Local diagnostic evidence contains settings and known mod strings only.
	var data = {"event": event, "ui_language": ui_locale, "target_language": target_language, "module_enabled": module_enabled, "enabled": enabled, "mode": mode, "busy": busy,
		"messages": messages.size(), "locale": TranslationServer.get_locale(),
		"sample": TranslationServer.translate("2D Sprite Rendering")}
	var f = File.new()
	if f.open("user://cgs-polyglot/diagnostic.json", File.WRITE) == OK:
		f.store_string(data.to_json())
		f.close()

# Integrate a real control into the game's existing mod grid. The scene and
# textures stay in the installed game; no game resources are redistributed.
func _strip_card_behavior(node):
 for signal_info in node.get_signal_list():
  var signal_name = signal_info["name"]
  for connection in node.get_signal_connection_list(signal_name):
   node.disconnect(signal_name, connection["target"], connection["method"])
 node.set_script(null)
 for child in node.get_children():
  _strip_card_behavior(child)

func _sync_mod_card():
 if mod_card_ref != null and mod_card_ref.get_ref() != null:
  var toggle = mod_switch_ref.get_ref()
  if toggle == null: return
  if toggle != null and toggle.is_pressed() != module_enabled:
   toggle.set_pressed(module_enabled)
  var mark = toggle.get_node("PolyglotTick")
  if module_enabled: mark.show()
  else: mark.hide()
  return
 var path = "/root/main/center/panel/container/content/list/container/scroll/container"
 if not has_node(path): return
 var grid = get_node(path)
 var card = null
 if grid.get_child_count() > 0:
  var sample = grid.get_child(0)
  if sample.has_node("margin/container/header/margin/top/control"): card = sample.duplicate()
 else:
  for name in ["list-item", "mod-list-item"]:
   var scene = load("res://scenes/mod/" + name + ".tscn")
   if scene != null:
    var candidate = scene.instance()
    if candidate.has_node("margin/container/header/margin/top/control"):
     card = candidate
     break
    candidate.free()
 if card == null: return
 _strip_card_behavior(card)
 card.set_name("CGSPolyglotModCard")
 var top = card.get_node("margin/container/header/margin/top")
 var toggle = top.get_node("control")
 toggle.set_toggle_mode(true)
 toggle.set_pressed(module_enabled)
 toggle.set_tooltip(_ui("Включить / выключить CGS Polyglot"))
 toggle.connect("toggled", self, "_mod_card_toggled")
 var mark = TextureFrame.new()
 mark.set_name("PolyglotTick")
 mark.set_texture(load("res://theme/icon/blue/tick-24x24.tex"))
 mark.set_expand(true)
 mark.set_pos(Vector2(16, 1))
 mark.set_size(Vector2(14, 14))
 mark.set_ignore_mouse(true)
 toggle.add_child(mark)
 if not module_enabled: mark.hide()
 top.get_node("title").set_text(_ui("CGS Polyglot — перевод модов"))
 top.get_node("unsubscribe").hide()
 card.get_node("margin/container/impact").hide()
 var text = card.get_node("margin/container/container/description")
 text.set_bbcode(_ui("Перевод модов на 16 языков игры.\nОфлайн на ПК или онлайн без ключей.\nПереключатель отключает перевод целиком.\nЯзык и режим — в настройках ниже."))
 card.get_node("margin/container/container/icon").hide()
 var settings = Button.new()
 settings.set_name("PolyglotSettings")
 settings.set_text(_ui("Настройки перевода"))
 settings.connect("pressed", self, "_open_panel")
 card.get_node("margin/container").add_child(settings)
 grid.add_child(card)
 grid.move_child(card, 0)
 mod_card_ref = weakref(card)
 mod_switch_ref = weakref(toggle)
 _refresh_ui_tree(card, true)
 _save_diagnostic("mod_card_added")

func _mod_card_toggled(value):
 if module_enabled == value: return
 module_enabled = value
 _save_settings()
 if value: entry_button.show()
 else: entry_button.hide()
 if value:
  if enabled:
   _load_previous()
   _start_translation()
 else:
  panel.hide()
  _cancel()
  _remove_translation()
  progress.set_value(0)
  status_label.set_text(_ui("Мод выключен в списке модов."))
 _save_diagnostic("mod_card_toggled")

func _content_font():
 var path = "res://fonts/cyrillic-normal.ttf"
 if target_language == "zh_CN" or target_language == "ja": path = "res://fonts/chinese-normal.otf"
 elif target_language == "ko": path = "res://fonts/korean-regular.otf"
 elif target_language == "th": path = "res://fonts/thai-normal.ttf"
 var value = DynamicFont.new()
 value.set_font_data(load(path))
 value.set_size(16)
 return value

func _apply_font(node):
 if content_font == null or node.has_meta("_cgs_pg_font"): return
 if not target_language in ["ja", "zh_CN", "ko", "th"]: return
 var key = "font"
 if node.is_type("RichTextLabel"): key = "normal_font"
 if not node.has_meta("_cgs_pg_font"):
  node.set_meta("_cgs_pg_font", node.get_font(key))
  node.set_meta("_cgs_pg_font_key", key)
 var value = DynamicFont.new()
 value.set_font_data(content_font.get_font_data())
 value.set_size(max(12, int(node.get_font(key).get_height()) - 3))
 node.add_font_override(key, value)
 if node.is_type("OptionButton") or node.is_type("PopupMenu"):
  node.set_meta("_cgs_pg_theme", {"value": node.get_theme()})
  var theme = Theme.new()
  if node.get_theme() != null: theme = node.get_theme().duplicate()
  theme.set_font("font", "PopupMenu", value)
  node.set_theme(theme)

func _restore_font(node):
 if node.has_meta("_cgs_pg_theme"):
  node.set_theme(node.get_meta("_cgs_pg_theme")["value"])
  node.set_meta("_cgs_pg_theme", null)
 if node.has_meta("_cgs_pg_font"):
  node.add_font_override(node.get_meta("_cgs_pg_font_key"), node.get_meta("_cgs_pg_font"))
  node.set_meta("_cgs_pg_font", null)
  node.set_meta("_cgs_pg_font_key", null)

func _active_mod_ids():
 var game_cfg = ConfigFile.new()
 if game_cfg.load("user://configuration.cfg.local") != OK: return []
 var values = game_cfg.get_value("CityGameStudio", "mod_list", null)
 if values == null: return []
 var ids = []
 for value in values: ids.append(str(int(value)))
 return ids

func _is_ru():
 return _game_ui_locale() == "ru"

func _game_ui_locale():
 var value = TranslationServer.get_locale().replace("-", "_")
 if value.to_lower() == "pt_br": return "pt_BR"
 var base = value.split("_")[0].to_lower()
 if base == "zh": return "zh_CN"
 if ui_catalog.has(base): return base
 return "en"

func _load_ui_catalog():
 var data = _read_json("res://Polyglot/ui_locales.json")
 # Development uses the catalog alongside this script; release uses res://.
 if data == null:
  var script_path = get_script().get_path().get_base_dir()
  data = _read_json(script_path + "/ui_locales.json")
 if data == null: return
 _use_ui_catalog(data)

func _use_ui_catalog(data):
 ui_language_names = data["language_names"]
 ui_sources = data["source_ids"]
 for locale in data["languages"]:
  var row = {}
  var values = data["languages"][locale]
  for i in range(data["keys"].size()):
   var key = data["keys"][i]
   row[key] = values[i]
   ui_sources[values[i]] = key
  ui_catalog[locale] = row

func _t(key):
 var locale = ui_locale
 if not ui_catalog.has(locale): locale = "en"
 if ui_catalog.has(locale) and ui_catalog[locale].has(key): return ui_catalog[locale][key]
 if key == "menu": return "Mod translation"
 return key

func _ui(text):
 if ui_sources.has(text): return _t(ui_sources[text])
 return text

func _language_name(index):
 if ui_language_names.has(ui_locale): return ui_language_names[ui_locale][index]
 return language_codes[index]

func _status_text(text, state):
 if ui_sources.has(text): return _ui(text)
 if state == "error" or state == "partial": return _t("generic_error")
 if state == "cancelled": return _t("cancelled")
 if state == "done": return _t("ready")
 return _t("translating")

func _ui_font_path():
 if ui_locale == "zh_CN" or ui_locale == "ja": return "res://fonts/chinese-normal.otf"
 if ui_locale == "ko": return "res://fonts/korean-regular.otf"
 if ui_locale == "th": return "res://fonts/thai-normal.ttf"
 return "res://fonts/cyrillic-normal.ttf"

func _refresh_ui(force = false):
 var locale = _game_ui_locale()
 if not force and locale == ui_locale: return
 ui_locale = locale
 var font_data = load(_ui_font_path())
 font.set_font_data(font_data)
 small_font.set_font_data(font_data)
 _refresh_ui_tree(layer)
 ui_refreshing = true
 var selected_language = language_choice.get_selected()
 var selected_mode = mode_choice.get_selected()
 language_choice.set_item_text(0, _t("original"))
 for i in range(language_codes.size()):
  language_choice.set_item_text(i + 1, _language_name(i))
 mode_choice.set_item_text(0, _t("offline"))
 mode_choice.set_item_text(1, _t("online"))
 language_choice.select(selected_language)
 mode_choice.select(selected_mode)
 language_choice.set_text(language_choice.get_item_text(selected_language))
 mode_choice.set_text(mode_choice.get_item_text(selected_mode))
 ui_refreshing = false
 _update_privacy()
 _render_stats()
 if mod_card_ref != null and mod_card_ref.get_ref() != null:
  _refresh_ui_tree(mod_card_ref.get_ref(), true)
 _save_diagnostic("ui_language_changed")

func _refresh_ui_tree(node, compact = false):
 if node == preview_label: return
 if node.is_type("Label") or node.is_type("Button"):
  var text = node.get_text()
  if ui_sources.has(text): node.set_text(_ui(text))
  var selected_font = font
  if compact or (node.has_meta("_pg_ui_small") and node.get_meta("_pg_ui_small")): selected_font = small_font
  node.add_font_override("font", selected_font)
  var tooltip = node.get_tooltip()
  if ui_sources.has(tooltip): node.set_tooltip(_ui(tooltip))
 elif node.is_type("RichTextLabel"):
  var text = node.get_bbcode()
  if ui_sources.has(text): node.set_bbcode(_ui(text))
  node.add_font_override("normal_font", small_font)
 for child in node.get_children(): _refresh_ui_tree(child, compact)

func _render_stats():
 if ui_stats.size() == 0:
  stats_label.set_text(_t("authored"))
  return
 var text = _t("stats").replace("{mods}", str(ui_stats["mods"]))
 text = text.replace("{new}", str(ui_stats["source_strings"]))
 text = text.replace("{kept}", str(ui_stats["preserved"]))
 stats_label.set_text(text)

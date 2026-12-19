"""SC-RiceyStreamDeck plugin entry point for StreamController 1.5+."""

from __future__ import annotations

import os
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk
from loguru import logger as log

import globals as gl
from src.backend.DeckManagement.InputIdentifier import Input
from src.backend.PluginManager.ActionHolder import ActionHolder
from src.backend.PluginManager.ActionInputSupport import ActionInputSupport
from src.backend.PluginManager.PluginBase import PluginBase

from .actions import ACTION_CLASSES, open_browser_url
from .bridge import StarDeckBridge
from .metadata import (
    ENCODER_ACTION_SPECS,
    KEYPAD_ACTION_SPECS,
    UPSTREAM_PLUGIN_UUID,
    streamcontroller_page_for_profile,
)

DEMO_MODES: list[tuple[str, str]] = [
    ("off", "Off (Live Game)"),
    ("data", "Fake Telemetry Data"),
    ("deaths", "Fake Data + Deaths"),
]

LOG_LEVELS: list[tuple[str, str]] = [
    ("error", "Error"),
    ("warn", "Warning"),
    ("info", "Info"),
    ("debug", "Debug"),
]


class SCRiceyStreamDeckPlugin(PluginBase):
    def __init__(self) -> None:
        super().__init__()
        self.has_plugin_settings = True
        self._status_row: Adw.ActionRow | None = None

        self.bridge = StarDeckBridge(
            plugin_dir=self.PATH,
            get_global_settings=self._get_global_settings,
            save_global_settings=self._save_global_settings,
            on_switch_page=self._on_switch_page,
            on_status_change=self._on_status_change,
        )
        self.bridge.start()

        key_support = {
            Input.Key: ActionInputSupport.SUPPORTED,
            Input.Dial: ActionInputSupport.UNSUPPORTED,
            Input.Touchscreen: ActionInputSupport.UNSUPPORTED,
        }
        dial_support = {
            Input.Key: ActionInputSupport.UNSUPPORTED,
            Input.Dial: ActionInputSupport.SUPPORTED,
            Input.Touchscreen: ActionInputSupport.UNSUPPORTED,
        }

        for suffix, short_id, display_name, description in KEYPAD_ACTION_SPECS:
            action_cls = ACTION_CLASSES[suffix]
            upstream_uuid = f"{UPSTREAM_PLUGIN_UUID}.{short_id}"
            self.add_action_holder(
                ActionHolder(
                    plugin_base=self,
                    action_core=action_cls,
                    action_id_suffix=suffix,
                    action_name=display_name,
                    icon=self._make_action_icon(upstream_uuid),
                    action_support=key_support,
                    description=description,
                )
            )

        for suffix, short_id, display_name, description in ENCODER_ACTION_SPECS:
            action_cls = ACTION_CLASSES[suffix]
            upstream_uuid = f"{UPSTREAM_PLUGIN_UUID}.{short_id}"
            self.add_action_holder(
                ActionHolder(
                    plugin_base=self,
                    action_core=action_cls,
                    action_id_suffix=suffix,
                    action_name=display_name,
                    icon=self._make_action_icon(upstream_uuid),
                    action_support=dial_support,
                    description=description,
                )
            )

        self.register(
            plugin_name="SC-RiceyStreamDeck",
            github_repo="https://github.com/ricey-uk/sc-RiceyStreamDeck",
            plugin_version="1.0.0",
            app_version="1.5.0-beta.16",
        )

    # ------------------------------------------------------------------
    # Icons
    # ------------------------------------------------------------------

    def _make_plugin_icon(self) -> Gtk.Widget:
        icon_path = os.path.join(self.PATH, "assets", "icon.svg")
        if os.path.isfile(icon_path):
            return Gtk.Image.new_from_file(icon_path)
        return Gtk.Image(icon_name="applications-games-symbolic")

    def _make_action_icon(self, upstream_uuid: str) -> Gtk.Widget:
        path = self.bridge.metadata.action_icon_path(upstream_uuid)
        if path and os.path.isfile(path):
            return Gtk.Image.new_from_file(path)
        return self._make_plugin_icon()

    def get_selector_icon(self) -> Gtk.Widget:
        return self._make_plugin_icon()

    # ------------------------------------------------------------------
    # Global settings persistence
    # ------------------------------------------------------------------

    def _get_global_settings(self) -> dict[str, Any]:
        return dict(self.get_settings() or {})

    def _save_global_settings(self, settings: dict[str, Any]) -> None:
        self.set_settings(dict(settings))

    def _update_global(self, key: str, value: Any, *, restart: bool = False) -> None:
        st = self._get_global_settings()
        if value is None or value == "":
            st.pop(key, None)
        else:
            st[key] = value
        self._save_global_settings(st)
        self.bridge.push_global_settings()
        if restart:
            self.bridge.restart_engine()

    # ------------------------------------------------------------------
    # Automatic & button-driven page switching
    # ------------------------------------------------------------------

    def _on_switch_page(self, profile_name: str, page_index: int, device_id: str = "") -> None:
        target_title = streamcontroller_page_for_profile(profile_name, page_index)
        if not target_title:
            log.debug(
                f"[SC-RiceyStreamDeck] Ignoring out-of-range page index {page_index} for profile '{profile_name}'"
            )
            return
        GLib.idle_add(self._switch_page_on_main, target_title, device_id)

    def _switch_page_on_main(self, target_title: str, device_id: str = "") -> bool:
        try:
            pages = gl.page_manager.get_pages()
            match_path: str | None = None
            for path in pages:
                stem = os.path.splitext(os.path.basename(path))[0]
                if stem == target_title:
                    match_path = path
                    break
            if match_path is None:
                log.warning(
                    f"[SC-RiceyStreamDeck] Page '{target_title}' not found in StreamController. "
                    "Run ./streamcontroller/install.sh to install generated deck pages."
                )
                return False

            controllers = list(getattr(gl.deck_manager, "deck_controller", None) or [])
            matched_controllers = []
            if device_id and device_id != "sc-ricey-mk2-01":
                for controller in controllers:
                    deck = getattr(controller, "deck", None)
                    serial = ""
                    try:
                        serial = str(deck.get_serial_number() or "").strip() if deck is not None else ""
                    except Exception:
                        pass
                    if serial == device_id:
                        matched_controllers.append(controller)
            targets = matched_controllers or controllers

            for controller in targets:
                active = getattr(controller, "active_page", None)
                active_path = getattr(active, "json_path", None) if active is not None else None
                if active_path and os.path.abspath(active_path) == os.path.abspath(match_path):
                    continue
                page = gl.page_manager.get_page(match_path, deck_controller=controller)
                controller.load_page(page)
        except Exception as exc:
            log.warning(f"[SC-RiceyStreamDeck] Failed switching to page '{target_title}': {exc}")
        return False

    # ------------------------------------------------------------------
    # Live status refresh
    # ------------------------------------------------------------------

    def _on_status_change(self) -> None:
        GLib.idle_add(self._refresh_status_row)

    def _refresh_status_row(self) -> bool:
        row = self._status_row
        if row is not None:
            try:
                row.set_subtitle(self.bridge.status_summary())
            except Exception:
                pass
        return False

    # ------------------------------------------------------------------
    # Global Plugin Settings GTK4 panel
    # ------------------------------------------------------------------

    def get_settings_area(self) -> Adw.PreferencesGroup:
        st = self._get_global_settings()
        group = Adw.PreferencesGroup(
            title="SC-RiceyStreamDeck",
            description="Native Linux bridge for Star Citizen's local gRPC telemetry service (unofficial).",
        )

        # Status + Restart
        status_row = Adw.ActionRow(
            title="Engine Status",
            subtitle=self.bridge.status_summary(),
        )
        restart_btn = Gtk.Button(label="Restart")
        restart_btn.set_valign(Gtk.Align.CENTER)
        restart_btn.connect("clicked", lambda _b: self.bridge.restart_engine())
        status_row.add_suffix(restart_btn)
        group.add(status_row)
        self._status_row = status_row

        # Full Web Inspector
        pi_row = Adw.ActionRow(
            title="Global Web Inspector",
            subtitle="Configure themes, terrain warnings, auto-switch rules & key intro animations",
        )
        open_btn = Gtk.Button(label="Open")
        open_btn.set_valign(Gtk.Align.CENTER)
        open_btn.add_css_class("suggested-action")
        open_btn.connect("clicked", lambda _b: open_browser_url(self.bridge.global_inspector_url()))
        pi_row.add_suffix(open_btn)
        pi_row.set_activatable_widget(open_btn)
        group.add(pi_row)

        # Auto passphrase from Wine/LUG prefix
        auto_pass = Adw.SwitchRow(
            title="Read Passphrase From Game Profile",
            subtitle="Auto-detects attributes.xml in ~/Games/star-citizen (LIVE/PTU/EPTU)",
        )
        auto_pass.set_active(bool(st.get("passphrase_from_game", True)))
        auto_pass.connect(
            "notify::active",
            lambda sw, _p: self._update_global("passphrase_from_game", bool(sw.get_active())),
        )
        group.add(auto_pass)

        # Manual passphrase
        pass_row = Adw.PasswordEntryRow(title="Telemetry Passphrase (manual override)")
        pass_row.set_text(str(st.get("passphrase") or ""))
        pass_row.set_show_apply_button(True)
        pass_row.connect(
            "apply",
            lambda entry: self._update_global("passphrase", entry.get_text().strip()),
        )
        group.add(pass_row)

        # Custom Wine prefix / Star Citizen dir
        dir_row = Adw.EntryRow(title="Star Citizen Folder (optional)")
        dir_row.set_text(str(st.get("_sc_ricey_game_dir") or ""))
        dir_row.set_show_apply_button(True)
        dir_row.connect(
            "apply",
            lambda entry: self._update_global("_sc_ricey_game_dir", entry.get_text().strip(), restart=True),
        )
        group.add(dir_row)

        # Host & Port
        host_row = Adw.EntryRow(title="Telemetry Host")
        host_row.set_text(str(st.get("host") or "127.0.0.1"))
        host_row.set_show_apply_button(True)
        host_row.connect(
            "apply",
            lambda entry: self._update_global("host", entry.get_text().strip() or "127.0.0.1"),
        )
        group.add(host_row)

        port_row = Adw.EntryRow(title="Telemetry Port")
        port_row.set_text(str(st.get("port") or 2942))
        port_row.set_show_apply_button(True)

        def on_port_apply(entry: Adw.EntryRow) -> None:
            raw = entry.get_text().strip()
            try:
                val = int(raw)
                if 1 <= val <= 65535:
                    self._update_global("port", val)
            except ValueError:
                pass

        port_row.connect("apply", on_port_apply)
        group.add(port_row)

        # Auto page switching
        auto_sw = Adw.SwitchRow(
            title="Automatic Page Switching",
            subtitle="Switch deck pages automatically based on live Star Citizen telemetry",
        )
        auto_sw.set_active(bool(st.get("auto_profile_switch", True)))
        auto_sw.connect(
            "notify::active",
            lambda sw, _p: self._update_global("auto_profile_switch", bool(sw.get_active())),
        )
        group.add(auto_sw)

        # Demo mode
        demo_row = Adw.ComboRow(
            title="Demo Mode",
            subtitle="Drive keys with fake telemetry to test layouts without launching the game",
        )
        demo_row.set_model(Gtk.StringList.new([lbl for _, lbl in DEMO_MODES]))
        cur_demo = str(st.get("demo_mode") or "off")
        demo_idx = next((i for i, (v, _) in enumerate(DEMO_MODES) if v == cur_demo), 0)
        demo_row.set_selected(demo_idx)
        demo_row.connect(
            "notify::selected",
            lambda c, _p: self._update_global("demo_mode", DEMO_MODES[c.get_selected()][0]),
        )
        group.add(demo_row)

        # Log level
        log_row = Adw.ComboRow(title="Engine Log Level")
        log_row.set_model(Gtk.StringList.new([lbl for _, lbl in LOG_LEVELS]))
        cur_log = str(st.get("log_level") or "info")
        log_idx = next((i for i, (v, _) in enumerate(LOG_LEVELS) if v == cur_log), 2)
        log_row.set_selected(log_idx)
        log_row.connect(
            "notify::selected",
            lambda c, _p: self._update_global("log_level", LOG_LEVELS[c.get_selected()][0]),
        )
        group.add(log_row)

        return group

    def on_uninstall(self) -> None:
        self.bridge.stop()
        super().on_uninstall()

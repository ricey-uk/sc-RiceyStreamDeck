"""StreamController 1.5 ActionCore implementations backed by CIG's native sc-streamdeck engine."""

from __future__ import annotations

import threading
import uuid
import webbrowser
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk
from loguru import logger as log
from PIL import Image

from src.backend.DeckManagement.InputIdentifier import Input
from src.backend.PluginManager.ActionCore import ActionCore
from src.backend.PluginManager.EventAssigner import EventAssigner

from .metadata import (
    ANNUNCIATORS,
    ENCODER_ACTION_SPECS,
    KEYPAD_ACTION_SPECS,
    MK2_PAGES,
    UPSTREAM_PLUGIN_UUID,
)

# Curated primary schema properties to show inline in StreamController's GTK4 panel.
# Every advanced color/font/layout/zone setting is editable via the "Open Full Web Inspector" button.
_PRIMARY_FIELDS: dict[str, list[str]] = {
    "trigger": ["action_name", "hold_to_confirm", "press_hold", "label_text"],
    "state-toggle": ["field_id", "toggle_style", "label_text"],
    "gauge": ["field_id", "visual", "label_text", "label_show", "value_show"],
    "annunciator": ["field_id", "label_text"],
    "boost": ["progress_style", "progress_layout", "label_text"],
    "flight-instrument": ["fi_metric", "fi_display", "fi_spd_unit", "label_text"],
    "master-mode": ["mm_press", "label_text"],
    "operator-mode": ["om_press", "label_text"],
    "quantum-drive": ["qd_press", "label_text"],
    "ship-status": ["ss_vital", "ss_display", "ss_press", "label_text"],
    "pilot": ["pl_view", "pl_seat", "pl_press", "label_text"],
    "mission": ["ms_press", "ms_progress", "label_text"],
    "navigation": ["nk_animate", "label_text"],
    "page-nav": ["nav_kind", "nav_page", "nav_label"],
    "status": ["gk_view", "label_text"],
}


def open_browser_url(url: str) -> None:
    """Opens a local HTTP URL in the user's host browser (Flatpak portal-friendly)."""
    try:
        Gio.AppInfo.launch_default_for_uri(url, None)
        return
    except Exception as exc:
        log.debug(f"[SC-RiceyStreamDeck] Gio launch_default_for_uri failed: {exc}")
    try:
        webbrowser.open(url)
    except Exception as exc:
        log.warning(f"[SC-RiceyStreamDeck] Failed to open URL {url}: {exc}")


class StarDeckKeyAction(ActionCore):
    """Base ActionCore proxying one StreamController key to sc-streamdeck via StarDeckBridge."""

    upstream_short_id: str = "status"
    controller_type: str = "Keypad"

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.has_configuration = True
        self._context: str = f"sc-{uuid.uuid4().hex}"
        self._registered: bool = False
        self._visual_lock = threading.Lock()
        self._pending_visual: tuple[Image.Image | None, str | None, str | None] | None = None
        self._visual_scheduled: bool = False
        self._last_title: str | None = None

        self.add_event_assigner(
            EventAssigner(
                id="key-down",
                ui_label="Key Down",
                default_events=[Input.Key.Events.DOWN],
                callback=self._on_key_down,
            )
        )
        self.add_event_assigner(
            EventAssigner(
                id="key-up",
                ui_label="Key Up",
                default_events=[Input.Key.Events.UP],
                callback=self._on_key_up,
            )
        )

    @property
    def upstream_uuid(self) -> str:
        return f"{UPSTREAM_PLUGIN_UUID}.{self.upstream_short_id}"

    def _get_coords(self) -> tuple[int, int]:
        ident = getattr(self, "input_ident", None)
        coords = getattr(ident, "coords", None)
        if isinstance(coords, (tuple, list)) and len(coords) == 2:
            return int(coords[0]), int(coords[1])
        index = getattr(ident, "index", None)
        if isinstance(index, int):
            return index, 0
        return 0, 0

    def _get_device_id(self) -> str:
        try:
            dc = getattr(self, "deck_controller", None)
            deck = getattr(dc, "deck", None) if dc is not None else None
            if deck is not None:
                serial = str(deck.get_serial_number() or "").strip()
                if serial:
                    return serial
        except Exception:
            pass
        return "sc-ricey-mk2-01"

    def _sync_device_geometry(self) -> None:
        try:
            dc = getattr(self, "deck_controller", None)
            deck = getattr(dc, "deck", None) if dc is not None else None
            if deck is None:
                return
            rows, cols = deck.key_layout()
            serial = ""
            try:
                serial = str(deck.get_serial_number() or "").strip()
            except Exception:
                pass
            name = ""
            try:
                name = str(deck.deck_type() or "").strip()
            except Exception:
                pass
            dials = 0
            try:
                dials = int(deck.dial_count() or 0)
            except Exception:
                pass
            if serial or (cols and rows):
                self.plugin_base.bridge.register_device(
                    serial or "sc-ricey-mk2-01", name or "Stream Deck", cols, rows, dials=dials
                )
        except Exception:
            pass

    # ------------------------------------------------------------------
    # StreamController lifecycle
    # ------------------------------------------------------------------

    def on_ready(self) -> None:
        self._sync_device_geometry()
        self._ensure_registered()

    def on_update(self) -> None:
        if not self._safe_is_present():
            self._ensure_unregistered()
            return
        if not self._registered:
            self._ensure_registered()
        else:
            img, title = self.plugin_base.bridge.get_slot_snapshot(self._context)
            self._apply_visual_now(img, title, None)

    def on_tick(self) -> None:
        present = self._safe_is_present()
        if present and not self._registered and getattr(self, "on_ready_called", False):
            self._ensure_registered()
        elif not present and self._registered:
            self._ensure_unregistered()

    def on_remove(self) -> None:
        self._ensure_unregistered()

    def on_removed_from_cache(self) -> None:
        self._ensure_unregistered()
        super().on_removed_from_cache()

    def _safe_is_present(self) -> bool:
        try:
            return bool(self.get_is_present())
        except Exception:
            return False

    def _ensure_registered(self) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is None:
            return
        if not self._safe_is_present():
            return
        if self._registered:
            return
        col, row = self._get_coords()
        settings = dict(self.get_settings() or {})
        page = getattr(self, "page", None)
        page_id = str(getattr(page, "json_path", "") or id(page) if page is not None else "")
        device_id = self._get_device_id()
        self._registered = True
        bridge.register_slot(
            context=self._context,
            action_uuid=self.upstream_uuid,
            column=col,
            row=row,
            settings=settings,
            on_visual=self._on_bridge_visual,
            on_settings=self._on_bridge_settings,
            controller=self.controller_type,
            page_id=page_id,
            on_evicted=self._on_bridge_evicted,
            device_id=device_id,
        )

    def _on_bridge_evicted(self) -> None:
        self._registered = False

    def _ensure_unregistered(self) -> None:
        if not self._registered:
            return
        self._registered = False
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is not None:
            bridge.unregister_slot(self._context)

    # ------------------------------------------------------------------
    # Input events
    # ------------------------------------------------------------------

    def _on_key_down(self, _data: Any = None) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is None:
            return
        if not self._registered:
            self._ensure_registered()
        bridge.send_key_down(self._context)

    def _on_key_up(self, _data: Any = None) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is None:
            return
        if self._registered:
            bridge.send_key_up(self._context)

    # ------------------------------------------------------------------
    # Visual & settings callbacks from bridge (called on background thread)
    # ------------------------------------------------------------------

    def _on_bridge_visual(
        self, image: Image.Image | None, title: str | None, flash: str | None
    ) -> None:
        with self._visual_lock:
            self._pending_visual = (image, title, flash)
            if self._visual_scheduled:
                return
            self._visual_scheduled = True
        GLib.idle_add(self._flush_visual)

    def _flush_visual(self) -> bool:
        with self._visual_lock:
            item = self._pending_visual
            self._pending_visual = None
            self._visual_scheduled = False
        if item is not None:
            self._apply_visual_now(*item)
        return False

    def _apply_visual_now(
        self, image: Image.Image | None, title: str | None, flash: str | None
    ) -> None:
        if not getattr(self, "on_ready_called", False):
            return
        if not self._safe_is_present():
            return
        try:
            if image is not None:
                self.set_media(image=image, size=1.0, update=True)
            if title != self._last_title:
                self._last_title = title
                # Only update center label if sc-streamdeck explicitly sends/clears a title.
                self.set_bottom_label(title or "", update=True)
            if flash == "alert":
                self.show_error(duration=1)
        except Warning:
            pass
        except Exception as exc:
            log.debug(f"[SC-RiceyStreamDeck] Visual apply skipped ({self.upstream_short_id}): {exc}")

    def _on_bridge_settings(self, new_settings: dict[str, Any]) -> None:
        GLib.idle_add(self._apply_settings_from_bridge, dict(new_settings))

    def _apply_settings_from_bridge(self, new_settings: dict[str, Any]) -> bool:
        try:
            self.set_settings(new_settings)
        except Exception as exc:
            log.debug(f"[SC-RiceyStreamDeck] Failed persisting settings from inspector: {exc}")
        return False

    def _save_setting(self, key: str, value: Any) -> None:
        st = dict(self.get_settings() or {})
        if value is None or value == "":
            st.pop(key, None)
        else:
            st[key] = value
        self.set_settings(st)
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is not None and self._registered:
            bridge.update_slot_settings(self._context, st)

    # ------------------------------------------------------------------
    # GTK4 Configuration Rows
    # ------------------------------------------------------------------

    def get_config_rows(self) -> list[Gtk.Widget]:
        rows: list[Gtk.Widget] = []
        bridge = self.plugin_base.bridge
        meta = bridge.metadata
        settings = dict(self.get_settings() or {})
        schema = meta.schemas.get(self.upstream_short_id) or {}
        props = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}

        # 1. Always show a prominent button to open CIG's full Property Inspector in the browser
        pi_row = Adw.ActionRow(
            title="Full Web Inspector",
            subtitle="Edit all colours, fonts, styles, presets & global settings live",
        )
        open_btn = Gtk.Button(label="Open")
        open_btn.set_valign(Gtk.Align.CENTER)
        open_btn.add_css_class("suggested-action")
        open_btn.connect("clicked", lambda _b: open_browser_url(bridge.inspector_url_for(self._context)))
        pi_row.add_suffix(open_btn)
        pi_row.set_activatable_widget(open_btn)
        rows.append(pi_row)

        # 2. Primary native GTK4 quick-edit rows
        wanted_keys = _PRIMARY_FIELDS.get(self.upstream_short_id, ["label_text"])
        for key in wanted_keys:
            widget = self._build_row_for_key(key, props.get(key), settings, meta)
            if widget is not None:
                rows.append(widget)

        return rows

    def _build_row_for_key(
        self,
        key: str,
        prop: dict[str, Any] | None,
        settings: dict[str, Any],
        meta: Any,
    ) -> Gtk.Widget | None:
        # Specialized rich pickers backed by generated JS tables
        if key == "action_name":
            choices = [("", "(None)")]
            for item in meta.game_actions:
                name = str(item.get("name") or "")
                label = str(item.get("label") or name)
                cat = str(item.get("category") or "")
                display = f"{label}  —  {name}" + (f" [{cat}]" if cat else "")
                choices.append((name, display))
            return self._make_combo_row("Game Action", "TriggerGameAction sent to Star Citizen", key, choices, settings)

        if key == "field_id":
            if self.upstream_short_id == "annunciator":
                choices = [("", "(None)")] + list(ANNUNCIATORS)
                return self._make_combo_row("Annunciator", "Ship warning lamp", key, choices, settings)
            pool = meta.toggle_fields if self.upstream_short_id == "state-toggle" else meta.fields
            choices = [("", "(None)")]
            for item in pool:
                fid = str(item.get("id") or "")
                long_lbl = str(item.get("long_label") or item.get("label") or fid)
                unit = item.get("unit")
                display = f"{long_lbl} ({unit})" if unit else long_lbl
                choices.append((fid, f"{display} — {fid}"))
            title = "Ship System" if self.upstream_short_id == "state-toggle" else "Telemetry Field"
            return self._make_combo_row(title, "Live value from sc-field-catalog", key, choices, settings)

        if key == "nav_page":
            choices = [("", "(Default)")] + [(p, p) for p in MK2_PAGES]
            return self._make_combo_row("Target Page", "SC-RiceyStreamDeck page to open", key, choices, settings)

        # Schema-driven fallback
        prop = prop or {}
        title = str(prop.get("title") or key.replace("_", " ").title())
        ptype = prop.get("type")

        one_of = prop.get("oneOf")
        if isinstance(one_of, list) and one_of:
            choices = [("", "(Default)")]
            for opt in one_of:
                if isinstance(opt, dict) and "const" in opt:
                    val = str(opt["const"])
                    lbl = str(opt.get("title") or val)
                    choices.append((val, lbl))
            return self._make_combo_row(title, "", key, choices, settings)

        enum_vals = prop.get("enum")
        if isinstance(enum_vals, list) and enum_vals:
            choices = [("", "(Default)")] + [(str(v), str(v)) for v in enum_vals]
            return self._make_combo_row(title, "", key, choices, settings)

        if ptype == "boolean":
            row = Adw.SwitchRow(title=title)
            row.set_active(bool(settings.get(key, prop.get("default", False))))
            row.connect("notify::active", lambda sw, _p, k=key: self._save_setting(k, bool(sw.get_active())))
            return row

        # Default string entry
        row = Adw.EntryRow(title=title)
        row.set_text(str(settings.get(key) or ""))
        row.set_show_apply_button(True)
        row.connect("apply", lambda entry, k=key: self._save_setting(k, entry.get_text().strip()))
        return row

    def _make_combo_row(
        self,
        title: str,
        subtitle: str,
        key: str,
        choices: list[tuple[str, str]],
        settings: dict[str, Any],
    ) -> Adw.ComboRow:
        cur = str(settings.get(key) or "")
        # Preserve unknown/custom values (e.g. from a newer game version or pi.html)
        if cur and all(val != cur for val, _ in choices):
            choices.append((cur, f"{cur} (custom)"))

        row = Adw.ComboRow(title=title)
        if subtitle:
            row.set_subtitle(subtitle)
        row.set_enable_search(True)
        row.set_model(Gtk.StringList.new([lbl for _, lbl in choices]))

        sel_idx = 0
        for i, (val, _) in enumerate(choices):
            if val == cur:
                sel_idx = i
                break
        row.set_selected(sel_idx)

        def on_changed(combo: Adw.ComboRow, _param: Any) -> None:
            pos = combo.get_selected()
            if 0 <= pos < len(choices):
                self._save_setting(key, choices[pos][0])

        row.connect("notify::selected", on_changed)
        return row


class StarDeckDialAction(StarDeckKeyAction):
    """Base ActionCore proxying one StreamController dial/encoder to sc-streamdeck."""

    controller_type: str = "Encoder"

    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.add_event_assigner(
            EventAssigner(
                id="dial-down",
                ui_label="Dial Push",
                default_events=[Input.Dial.Events.DOWN],
                callback=self._on_dial_down,
            )
        )
        self.add_event_assigner(
            EventAssigner(
                id="dial-up",
                ui_label="Dial Release",
                default_events=[Input.Dial.Events.UP],
                callback=self._on_dial_up,
            )
        )
        self.add_event_assigner(
            EventAssigner(
                id="dial-cw",
                ui_label="Dial Turn CW",
                default_events=[Input.Dial.Events.TURN_CW],
                callback=self._on_dial_cw,
            )
        )
        self.add_event_assigner(
            EventAssigner(
                id="dial-ccw",
                ui_label="Dial Turn CCW",
                default_events=[Input.Dial.Events.TURN_CCW],
                callback=self._on_dial_ccw,
            )
        )
        self.add_event_assigner(
            EventAssigner(
                id="dial-touch",
                ui_label="Touchscreen Tap",
                default_events=[Input.Dial.Events.SHORT_TOUCH_PRESS],
                callback=self._on_touch_tap,
            )
        )

    def _on_dial_down(self, _data: Any = None) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is None:
            return
        if not self._registered:
            self._ensure_registered()
        bridge.send_dial_down(self._context)

    def _on_dial_up(self, _data: Any = None) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is not None and self._registered:
            bridge.send_dial_up(self._context)

    def _on_dial_cw(self, _data: Any = None) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is None:
            return
        if not self._registered:
            self._ensure_registered()
        bridge.send_dial_rotate(self._context, 1)

    def _on_dial_ccw(self, _data: Any = None) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is None:
            return
        if not self._registered:
            self._ensure_registered()
        bridge.send_dial_rotate(self._context, -1)

    def _on_touch_tap(self, _data: Any = None) -> None:
        bridge = getattr(self.plugin_base, "bridge", None)
        if bridge is None:
            return
        if not self._registered:
            self._ensure_registered()
        bridge.send_touch_tap(self._context)


def _make_action_class(suffix: str, short_id: str, base: type[StarDeckKeyAction] = StarDeckKeyAction) -> type[StarDeckKeyAction]:
    return type(
        f"{suffix}Action",
        (base,),
        {"upstream_short_id": short_id},
    )


ACTION_CLASSES: dict[str, type[StarDeckKeyAction]] = {
    **{
        suffix: _make_action_class(suffix, short_id, StarDeckKeyAction)
        for suffix, short_id, _, _ in KEYPAD_ACTION_SPECS
    },
    **{
        suffix: _make_action_class(suffix, short_id, StarDeckDialAction)
        for suffix, short_id, _, _ in ENCODER_ACTION_SPECS
    },
}

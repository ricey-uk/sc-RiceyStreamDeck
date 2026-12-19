"""Metadata loader for the staged sc-streamdeck bundle (manifest, actions, fields, schemas, profiles)."""

from __future__ import annotations

import json
import os
import re
from typing import Any

UPSTREAM_PLUGIN_UUID = "com.cloudimperiumgames.stardeck"
UPSTREAM_PROFILE_NAME_MK2 = "StarDeck MK2"

# Matches profiles/mk2.toml page order (zero-based index used by switchToProfile).
MK2_PAGES: list[str] = [
    "Flight",
    "Ship",
    "On Foot",
    "Social",
    "Mining",
    "Salvage",
    "Scanning",
]

XL_PAGES: list[str] = [
    "Flight",
    "Ship",
    "Ship Weapons",
    "Ship IFCS",
    "On Foot",
    "Social",
    "Mining",
    "Salvage",
    "Scanning",
]

PLUS_PAGES: list[str] = [
    "Flight",
    "On Foot",
    "Mining",
    "Salvage",
    "Scanning",
]

PAGE_PREFIX = "SC-RiceyStreamDeck - "

# Authoritative metadata for every bundled Stream Deck profile (matches upstream profiles.toml).
# Keys are upstream profile names emitted in `switchToProfile` (`profiles/<name>`).
PROFILE_SPECS: dict[str, dict[str, Any]] = {
    "StarDeck MK2": {
        "id": "mk2",
        "label": "Stream Deck MK.2",
        "device_type": 0,
        "columns": 5,
        "rows": 3,
        "encoders": 0,
        "page_prefix": "SC-RiceyStreamDeck - ",
        "pages": MK2_PAGES,
    },
    "StarDeck Mini": {
        "id": "mini",
        "label": "Stream Deck Mini",
        "device_type": 1,
        "columns": 3,
        "rows": 2,
        "encoders": 0,
        "page_prefix": "SC-RiceyStreamDeck Mini - ",
        "pages": MK2_PAGES,
    },
    "StarDeck XL": {
        "id": "xl",
        "label": "Stream Deck XL",
        "device_type": 2,
        "columns": 8,
        "rows": 4,
        "encoders": 0,
        "page_prefix": "SC-RiceyStreamDeck XL - ",
        "pages": XL_PAGES,
    },
    "StarDeck Mobile": {
        "id": "mobile",
        "label": "Stream Deck Mobile",
        "device_type": 3,
        "columns": 5,
        "rows": 3,
        "encoders": 0,
        "page_prefix": "SC-RiceyStreamDeck Mobile - ",
        "pages": MK2_PAGES,
    },
    "StarDeck Plus": {
        "id": "plus",
        "label": "Stream Deck +",
        "device_type": 7,
        "columns": 4,
        "rows": 2,
        "encoders": 4,
        "page_prefix": "SC-RiceyStreamDeck Plus - ",
        "pages": PLUS_PAGES,
    },
    "StarDeck Neo": {
        "id": "neo",
        "label": "Stream Deck Neo",
        "device_type": 9,
        "columns": 4,
        "rows": 2,
        "encoders": 0,
        "page_prefix": "SC-RiceyStreamDeck Neo - ",
        "pages": MK2_PAGES,
    },
    "StarDeck Virtual": {
        "id": "virtual",
        "label": "Virtual Stream Deck",
        "device_type": 11,
        "columns": 3,
        "rows": 4,
        "encoders": 0,
        "page_prefix": "SC-RiceyStreamDeck Virtual - ",
        "pages": MK2_PAGES,
    },
    "StarDeck Galleon": {
        "id": "galleon",
        "label": "Galleon 100 SD",
        "device_type": 12,
        "columns": 3,
        "rows": 4,
        "encoders": 4,
        "page_prefix": "SC-RiceyStreamDeck Galleon - ",
        "pages": MK2_PAGES,
    },
    "StarDeck Plus XL": {
        "id": "plus-xl",
        "label": "Stream Deck + XL",
        "device_type": 13,
        "columns": 9,
        "rows": 4,
        "encoders": 6,
        "page_prefix": "SC-RiceyStreamDeck Plus XL - ",
        "pages": XL_PAGES,
    },
}

# Maps StreamController action_id_suffix -> (upstream UUID suffix, display name, short description)
KEYPAD_ACTION_SPECS: list[tuple[str, str, str, str]] = [
    ("Trigger", "trigger", "Trigger Action", "Fire a Star Citizen game action (e.g. landing gear, lights, ping)."),
    ("StateToggle", "state-toggle", "State Toggle", "Fire a game action and mirror its live ship state onto the key."),
    ("Gauge", "gauge", "Gauge", "Display a live telemetry value as a number, bar, ring, graph, EKG, or tape."),
    ("Annunciator", "annunciator", "Annunciator", "Display a ship warning lamp (hit, proximity, missile, power, shields, etc.)."),
    ("Boost", "boost", "Boost", "Show boost output while spooling and reserves while running."),
    ("FlightInstrument", "flight-instrument", "Flight Instrument", "Show heading, speed, altitude, radar altitude, VSI, or atmosphere."),
    ("MasterMode", "master-mode", "Master Mode", "Show and switch the ship's master mode (NAV, SCM, SMP)."),
    ("OperatorMode", "operator-mode", "Operator Mode", "Show and cycle the seat's operator mode (guns, missiles, scan, mine, salvage)."),
    ("QuantumDrive", "quantum-drive", "Quantum Drive", "Show quantum drive state, spool, calibration, and destination."),
    ("ShipStatus", "ship-status", "Ship Status", "Show shields, hull, hydrogen fuel, or quantum fuel with low/critical alerts."),
    ("Pilot", "pilot", "Pilot", "Show CrimeStat emblem, pilot name, and armistice badge."),
    ("Mission", "mission", "Mission", "Show the tracked contract, objectives completed, and time remaining."),
    ("Navigation", "navigation", "Navigation", "Show current location hierarchy (system/planet/moon/place)."),
    ("PageNav", "page-nav", "Page Navigation", "Switch to another SC-RiceyStreamDeck page."),
    ("GameStatus", "status", "Game Status", "Show connection state, telemetry status, or FPS debug readout."),
]

ENCODER_ACTION_SPECS: list[tuple[str, str, str, str]] = [
    ("EncoderInstruments", "encoder-instruments", "Flight Instruments (Dial)", "Rotate/push dial to cycle live flight instruments on the touch strip."),
    ("EncoderMasterMode", "encoder-master-mode", "Master Mode (Dial)", "Rotate right for NAV, left for SCM, or push to cycle master mode."),
    ("EncoderNavigation", "encoder-navigation", "Navigation & Quantum (Dial)", "Rotate between location and quantum status; push to select quantum mode."),
    ("EncoderGame", "encoder-game", "Game Status & Perf (Dial)", "Push for connection state or performance; rotate graph window."),
    ("EncoderMission", "encoder-mission", "Mission Tracker (Dial)", "Rotate to scroll objectives; push to toggle contract overview."),
    ("EncoderPilot", "encoder-pilot", "Pilot & CrimeStat (Dial)", "Push for pilot/law view; rotate name or CrimeStat ladder."),
    ("EncoderShip", "encoder-ship", "Ship Vitals (Dial)", "Rotate tabs across shields, hull, fuel; push to cycle style."),
]

UUID_TO_SUFFIX: dict[str, str] = {
    f"{UPSTREAM_PLUGIN_UUID}.{short}": suffix
    for suffix, short, _, _ in (KEYPAD_ACTION_SPECS + ENCODER_ACTION_SPECS)
}

SUFFIX_TO_UUID: dict[str, str] = {
    suffix: f"{UPSTREAM_PLUGIN_UUID}.{short}"
    for suffix, short, _, _ in (KEYPAD_ACTION_SPECS + ENCODER_ACTION_SPECS)
}

ANNUNCIATORS: list[tuple[str, str]] = [
    ("ann_pwr", "Power"),
    ("ann_wpn", "Weapons"),
    ("ann_thr", "Thrusters"),
    ("ann_shld", "Shields"),
    ("ann_cool", "Cooling"),
    ("ann_qdrv", "Quantum Drive"),
    ("ann_radr", "Radar"),
    ("ann_prox", "Proximity"),
    ("ann_hit", "Hit"),
    ("ann_misl", "Missile"),
]

# Stream Deck device type constants matching sd-protocol DeviceType
DECK_TYPES: dict[str, tuple[int, int, int, str]] = {
    spec["id"]: (spec["device_type"], spec["columns"], spec["rows"], spec["label"])
    for spec in PROFILE_SPECS.values()
}


def detect_device_type(name: str, columns: int, rows: int, dials: int = 0) -> int:
    """Map StreamController deck name + geometry + dial count to Elgato DeviceType."""
    low = (name or "").strip().lower()
    if "plus xl" in low or "+ xl" in low or (columns, rows) == (9, 4):
        return 13
    if "xl" in low or (columns, rows) == (8, 4):
        return 2
    if "mini" in low or (columns, rows) == (3, 2):
        return 1
    if "neo" in low:
        return 9
    if "plus" in low or "+" in low:
        return 7
    if "galleon" in low:
        return 12
    if "virtual" in low:
        return 11
    if "mobile" in low:
        return 3
    if (columns, rows) == (4, 2):
        return 7 if dials > 0 else 9
    if (columns, rows) == (3, 4):
        return 12 if dials > 0 else 11
    return 0


def streamcontroller_page_name(upstream_page: str, profile_name: str = UPSTREAM_PROFILE_NAME_MK2) -> str:
    spec = PROFILE_SPECS.get(profile_name) or PROFILE_SPECS[UPSTREAM_PROFILE_NAME_MK2]
    return f"{spec['page_prefix']}{upstream_page}"


def streamcontroller_page_for_profile(profile_name: str, page_index: int) -> str | None:
    """Resolve `(profile_name, zero_based_page_index)` to the exact StreamController page stem."""
    spec = PROFILE_SPECS.get(profile_name) or PROFILE_SPECS[UPSTREAM_PROFILE_NAME_MK2]
    pages: list[str] = spec["pages"]
    if 0 <= page_index < len(pages):
        return f"{spec['page_prefix']}{pages[page_index]}"
    return None


def _parse_window_js_array(path: str, var_name: str) -> list[dict[str, Any]]:
    """Extracts the JSON literal assigned to `window.<var_name> = [...];`."""
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
        pattern = rf"window\.{re.escape(var_name)}\s*=\s*(\[.*\])\s*;?"
        match = re.search(pattern, text, flags=re.DOTALL)
        if not match:
            return []
        raw_json = re.sub(r",\s*\]", "]", match.group(1))
        data = json.loads(raw_json)
        return data if isinstance(data, list) else []
    except Exception:
        return []


class BundleMetadata:
    """Cached view of manifest.json, generated JS tables, and JSON schemas inside `bundle/`."""

    def __init__(self, bundle_dir: str):
        self.bundle_dir = bundle_dir
        self.manifest: dict[str, Any] = {}
        self.actions_by_uuid: dict[str, dict[str, Any]] = {}
        self.game_actions: list[dict[str, Any]] = []
        self.fields: list[dict[str, Any]] = []
        self.toggle_fields: list[dict[str, Any]] = []
        self.schemas: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        manifest_path = os.path.join(self.bundle_dir, "manifest.json")
        if os.path.isfile(manifest_path):
            try:
                with open(manifest_path, "r", encoding="utf-8") as fh:
                    self.manifest = json.load(fh)
            except Exception:
                self.manifest = {}
        else:
            self.manifest = {}

        self.actions_by_uuid = {
            a["UUID"]: a
            for a in self.manifest.get("Actions", [])
            if isinstance(a, dict) and "UUID" in a
        }

        pi_dir = os.path.join(self.bundle_dir, "propertyinspector")
        self.game_actions = _parse_window_js_array(os.path.join(pi_dir, "actions.js"), "SC_ACTIONS")
        self.fields = _parse_window_js_array(os.path.join(pi_dir, "fields.js"), "SC_FIELDS")
        self.toggle_fields = [
            f for f in self.fields if str(f.get("access", "ReadOnly")) != "ReadOnly"
        ]

        self.schemas.clear()
        assistant_dir = os.path.join(self.bundle_dir, "assistant")
        if os.path.isdir(assistant_dir):
            for fname in os.listdir(assistant_dir):
                if fname.endswith(".json"):
                    short = fname[:-5]
                    try:
                        with open(os.path.join(assistant_dir, fname), "r", encoding="utf-8") as fh:
                            self.schemas[short] = json.load(fh)
                    except Exception:
                        pass

    def default_state_image_path(self, action_uuid: str, state: int = 0) -> str | None:
        entry = self.actions_by_uuid.get(action_uuid)
        if not entry:
            return None
        states = entry.get("States") or []
        if not states:
            return None
        idx = state if 0 <= state < len(states) else 0
        rel = states[idx].get("Image")
        if not rel:
            return None
        return self.resolve_image_path(rel)

    def action_icon_path(self, action_uuid: str) -> str | None:
        entry = self.actions_by_uuid.get(action_uuid)
        if not entry:
            return None
        rel = entry.get("Icon")
        if not rel:
            return None
        return self.resolve_image_path(rel)

    def resolve_image_path(self, rel_path: str) -> str | None:
        """Resolves a Stream Deck relative asset path confined strictly inside `bundle_dir`."""
        if not rel_path:
            return None
        clean = rel_path.replace("\\", "/").lstrip("/")
        if ".." in clean.split("/"):
            return None
        bundle_real = os.path.realpath(self.bundle_dir)
        candidates = []
        if clean.lower().endswith((".png", ".svg", ".jpg", ".jpeg", ".gif")):
            stem, ext = os.path.splitext(clean)
            candidates.extend([f"{stem}@2x{ext}", clean])
        else:
            candidates.extend([f"{clean}@2x.png", f"{clean}.png", f"{clean}.svg", clean])
        for cand in candidates:
            full = os.path.realpath(os.path.join(bundle_real, cand))
            if full.startswith(bundle_real + os.sep) and os.path.isfile(full):
                return full
        return None

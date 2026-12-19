#!/usr/bin/env python3
"""Convert generated .streamDeckProfile archives into StreamController 1.5+ page JSON files."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from typing import Any

# Mirror upstream xtask/src/profiles.rs `page_directory` base32 encoding
_PAGE_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTVW"
_MAX_MANIFEST_BYTES = 2 * 1024 * 1024

UPSTREAM_PLUGIN_UUID = "com.cloudimperiumgames.stardeck"
SC_PLUGIN_ID = "uk_ricey_SCRiceyStreamDeck"

SHORT_TO_SUFFIX: dict[str, str] = {
    "trigger": "Trigger",
    "state-toggle": "StateToggle",
    "gauge": "Gauge",
    "annunciator": "Annunciator",
    "boost": "Boost",
    "flight-instrument": "FlightInstrument",
    "master-mode": "MasterMode",
    "operator-mode": "OperatorMode",
    "quantum-drive": "QuantumDrive",
    "ship-status": "ShipStatus",
    "pilot": "Pilot",
    "mission": "Mission",
    "navigation": "Navigation",
    "page-nav": "PageNav",
    "status": "GameStatus",
    "encoder-instruments": "EncoderInstruments",
    "encoder-master-mode": "EncoderMasterMode",
    "encoder-navigation": "EncoderNavigation",
    "encoder-game": "EncoderGame",
    "encoder-mission": "EncoderMission",
    "encoder-pilot": "EncoderPilot",
    "encoder-ship": "EncoderShip",
}

# All 9 upstream Stream Deck profiles (matches upstream profiles.toml)
ALL_DECK_PROFILES: list[tuple[str, str, str, list[tuple[int, int]]]] = [
    # (deck_id, archive_filename, page_prefix, dial_positions)
    ("mk2", "StarDeck MK2.streamDeckProfile", "SC-RiceyStreamDeck - ", []),
    ("mini", "StarDeck Mini.streamDeckProfile", "SC-RiceyStreamDeck Mini - ", []),
    ("xl", "StarDeck XL.streamDeckProfile", "SC-RiceyStreamDeck XL - ", []),
    ("mobile", "StarDeck Mobile.streamDeckProfile", "SC-RiceyStreamDeck Mobile - ", []),
    ("plus", "StarDeck Plus.streamDeckProfile", "SC-RiceyStreamDeck Plus - ", [(0, 0), (1, 0), (2, 0), (3, 0)]),
    ("neo", "StarDeck Neo.streamDeckProfile", "SC-RiceyStreamDeck Neo - ", []),
    ("virtual", "StarDeck Virtual.streamDeckProfile", "SC-RiceyStreamDeck Virtual - ", []),
    ("galleon", "StarDeck Galleon.streamDeckProfile", "SC-RiceyStreamDeck Galleon - ", [(0, 0), (1, 0), (0, 1), (1, 1)]),
    ("plus-xl", "StarDeck Plus XL.streamDeckProfile", "SC-RiceyStreamDeck Plus XL - ", [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0)]),
]


def page_directory(uuid_str: str) -> str:
    hex_str = uuid_str.replace("-", "")
    value = int(hex_str, 16)
    digits = ["0"] * 26
    digits[25] = _PAGE_DIGITS[(value & 0b111) << 2]
    value >>= 3
    for i in range(24, -1, -1):
        digits[i] = _PAGE_DIGITS[value & 31]
        value >>= 5
    return "".join(digits) + "Z"


def _safe_page_stem(name: str, fallback: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9 _-]+", "", name).strip()
    return clean or fallback


def _read_zip_json(zf: zipfile.ZipFile, name: str) -> dict[str, Any]:
    with zf.open(name, "r") as fh:
        raw = fh.read(_MAX_MANIFEST_BYTES + 1)
    if len(raw) > _MAX_MANIFEST_BYTES:
        raise ValueError(f"ZIP entry exceeds {_MAX_MANIFEST_BYTES} bytes: {name}")
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {name}")
    return data


def _make_action_slot(suffix: str, settings: dict[str, Any]) -> dict[str, Any]:
    return {
        "states": {
            "0": {
                "actions": [
                    {
                        "id": f"{SC_PLUGIN_ID}::{suffix}",
                        "settings": settings,
                    }
                ],
                "image-control-action": 0,
                "label-control-actions": [0, 0, 0],
            }
        }
    }


def convert_profile(
    profile_path: str,
    out_dir: str,
    prefix: str = "SC-RiceyStreamDeck - ",
    dial_positions: list[tuple[int, int]] | None = None,
) -> list[str]:
    if not os.path.isfile(profile_path):
        raise FileNotFoundError(f"Profile archive not found: {profile_path}")

    os.makedirs(out_dir, exist_ok=True)
    written: list[str] = []
    dial_index_by_coord = {coord: idx for idx, coord in enumerate(dial_positions or [])}

    with zipfile.ZipFile(profile_path, "r") as zf:
        names = set(zf.namelist())
        manifests = sorted((n for n in names if n.endswith("manifest.json")), key=len)
        if not manifests:
            raise ValueError(f"No manifest.json found in {profile_path}")

        root_manifest_name = manifests[0]
        root_dir = root_manifest_name[: -len("manifest.json")]
        root_manifest = _read_zip_json(zf, root_manifest_name)

        page_uuids: list[str] = root_manifest.get("Pages", {}).get("Pages", [])
        for page_idx, page_uuid in enumerate(page_uuids):
            pdir = page_directory(page_uuid)
            pm_name = f"{root_dir}Profiles/{pdir}/manifest.json"
            if pm_name not in names:
                print(f"warning: missing page manifest {pm_name} for {page_uuid}", file=sys.stderr)
                continue

            pm = _read_zip_json(zf, pm_name)
            page_name = _safe_page_stem(str(pm.get("Name") or ""), f"Page {page_idx + 1}")

            keys_out: dict[str, Any] = {}
            dials_out: dict[str, Any] = {}

            for ctrl in pm.get("Controllers", []):
                ctrl_type = ctrl.get("Type")
                actions = ctrl.get("Actions") or {}
                for coord_key, action_obj in sorted(actions.items()):
                    if "," not in coord_key or not isinstance(action_obj, dict):
                        continue
                    col_s, row_s = coord_key.split(",", 1)
                    col, row = int(col_s), int(row_s)

                    uuid_val = str(action_obj.get("UUID") or "")
                    if not uuid_val.startswith(UPSTREAM_PLUGIN_UUID + "."):
                        continue
                    short = uuid_val.split(".", 3)[-1]
                    suffix = SHORT_TO_SUFFIX.get(short)
                    if suffix is None:
                        continue

                    settings = dict(action_obj.get("Settings") or {})
                    if ctrl_type == "Encoder":
                        dial_idx = dial_index_by_coord.get((col, row), col)
                        dials_out[str(dial_idx)] = _make_action_slot(suffix, settings)
                    elif ctrl_type in (None, "Keypad"):
                        keys_out[f"{col}x{row}"] = _make_action_slot(suffix, settings)

            page_payload: dict[str, Any] = {"keys": keys_out}
            if dials_out:
                page_payload["dials"] = dials_out

            out_name = f"{prefix}{page_name}.json"
            out_path = os.path.join(out_dir, out_name)
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump(page_payload, fh, indent=2)
                fh.write("\n")
            written.append(out_path)
            extra = f", {len(dials_out)} dials" if dials_out else ""
            print(f"[{page_idx}] {out_name} ({len(keys_out)} keys{extra})")

    return written


def convert_all_profiles(profiles_dir: str, out_root: str) -> list[str]:
    written: list[str] = []
    for deck_id, archive_name, prefix, dial_positions in ALL_DECK_PROFILES:
        archive_path = os.path.join(profiles_dir, archive_name)
        if not os.path.isfile(archive_path):
            print(f"warning: skipping missing archive {archive_path}", file=sys.stderr)
            continue
        deck_out = os.path.join(out_root, deck_id)
        print(f"--- StreamController pages: {deck_id} ({archive_name}) ---")
        written.extend(convert_profile(archive_path, deck_out, prefix=prefix, dial_positions=dial_positions))
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate StreamController pages for all 9 Stream Deck profiles into <out>/<deck_id>/",
    )
    parser.add_argument(
        "--profiles-dir",
        default="upstream/com.cloudimperiumgames.stardeck.sdPlugin/profiles",
        help="Directory containing generated .streamDeckProfile archives (used with --all)",
    )
    parser.add_argument(
        "--profile",
        default="upstream/com.cloudimperiumgames.stardeck.sdPlugin/profiles/StarDeck MK2.streamDeckProfile",
        help="Path to a single .streamDeckProfile zip archive",
    )
    parser.add_argument(
        "--out",
        default="streamcontroller/pages",
        help="Output directory for StreamController page JSON files",
    )
    parser.add_argument(
        "--prefix",
        default="SC-RiceyStreamDeck - ",
        help="Filename prefix for single-profile mode",
    )
    args = parser.parse_args()
    if args.all:
        convert_all_profiles(args.profiles_dir, args.out)
    else:
        convert_profile(args.profile, args.out, prefix=args.prefix)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

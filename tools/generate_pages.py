#!/usr/bin/env python3
"""Convert a generated .streamDeckProfile archive into StreamController 1.5+ page JSON files."""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from typing import Any

# Mirror upstream xtask/src/profiles.rs `page_directory` base32 encoding
_PAGE_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTVW"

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
}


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


def convert_profile(profile_path: str, out_dir: str, prefix: str = "SC-RiceyStreamDeck - ") -> list[str]:
    if not os.path.isfile(profile_path):
        raise FileNotFoundError(f"Profile archive not found: {profile_path}")

    os.makedirs(out_dir, exist_ok=True)
    written: list[str] = []

    with zipfile.ZipFile(profile_path, "r") as zf:
        names = set(zf.namelist())
        manifests = sorted((n for n in names if n.endswith("manifest.json")), key=len)
        if not manifests:
            raise ValueError(f"No manifest.json found in {profile_path}")

        root_manifest_name = manifests[0]
        root_dir = root_manifest_name[: -len("manifest.json")]
        root_manifest = json.loads(zf.read(root_manifest_name).decode("utf-8"))

        page_uuids: list[str] = root_manifest.get("Pages", {}).get("Pages", [])
        for page_idx, page_uuid in enumerate(page_uuids):
            pdir = page_directory(page_uuid)
            pm_name = f"{root_dir}Profiles/{pdir}/manifest.json"
            if pm_name not in names:
                print(f"warning: missing page manifest {pm_name} for {page_uuid}", file=sys.stderr)
                continue

            pm = json.loads(zf.read(pm_name).decode("utf-8"))
            page_name = str(pm.get("Name") or f"Page {page_idx + 1}").strip()

            keys_out: dict[str, Any] = {}
            for ctrl in pm.get("Controllers", []):
                if ctrl.get("Type") not in (None, "Keypad"):
                    continue
                actions = ctrl.get("Actions") or {}
                for coord_key, action_obj in sorted(actions.items()):
                    if "," not in coord_key or not isinstance(action_obj, dict):
                        continue
                    col_s, row_s = coord_key.split(",", 1)
                    sc_coord = f"{int(col_s)}x{int(row_s)}"

                    uuid_val = str(action_obj.get("UUID") or "")
                    if not uuid_val.startswith(UPSTREAM_PLUGIN_UUID + "."):
                        continue
                    short = uuid_val.split(".", 3)[-1]
                    suffix = SHORT_TO_SUFFIX.get(short)
                    if suffix is None:
                        continue

                    settings = dict(action_obj.get("Settings") or {})
                    keys_out[sc_coord] = {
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

            out_name = f"{prefix}{page_name}.json"
            out_path = os.path.join(out_dir, out_name)
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump({"keys": keys_out}, fh, indent=2)
                fh.write("\n")
            written.append(out_path)
            print(f"[{page_idx}] {out_name} ({len(keys_out)} keys)")

    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        default="upstream/com.cloudimperiumgames.stardeck.sdPlugin/profiles/StarDeck MK2.streamDeckProfile",
        help="Path to the generated .streamDeckProfile zip archive",
    )
    parser.add_argument(
        "--out",
        default="streamcontroller/pages",
        help="Output directory for StreamController page JSON files",
    )
    parser.add_argument(
        "--prefix",
        default="SC-RiceyStreamDeck - ",
        help="Filename prefix for generated StreamController pages",
    )
    args = parser.parse_args()
    convert_profile(args.profile, args.out, prefix=args.prefix)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

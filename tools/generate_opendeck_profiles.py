#!/usr/bin/env python3
"""Generate OpenDeck DiskProfile JSON files (Auto multi-page profile + 7 individual MK.2 profiles)."""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from typing import Any

_PAGE_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTVW"

OPENDECK_PLUGIN_FOLDER = "uk.ricey.sc-riceystreamdeck.sdPlugin"
STARTERPACK_PLUGIN_FOLDER = "com.amansprojects.starterpack.sdPlugin"
STARTERPACK_SWITCH_UUID = "com.amansprojects.starterpack.switchprofile"
AUTO_SLOT_UUID = "com.cloudimperiumgames.stardeck.auto-slot"
PAGE_NAV_UUID = "com.cloudimperiumgames.stardeck.page-nav"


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


def resolve_rel_icon(plugin_dir: str, plugin_folder: str, rel: str) -> str:
    """Resolve a manifest relative icon path to OpenDeck's portable `plugins/<folder>/...` form."""
    if not rel or rel == "actionDefaultImage":
        return rel
    clean = rel.replace("\\", "/").lstrip("/")
    for suffix in (".svg", "@2x.png", ".png", ""):
        cand = clean + suffix if not clean.endswith((".svg", ".png", ".jpg")) else clean
        if os.path.isfile(os.path.join(plugin_dir, cand)):
            return f"plugins/{plugin_folder}/{cand}"
    return f"plugins/{plugin_folder}/{clean}.png"


def make_action_state(
    image: str,
    name: str = "",
    text: str = "",
    show: bool = True,
) -> dict[str, Any]:
    return {
        "image": image,
        "image_override": None,
        "image_scale": 100,
        "background_colour": "#000000",
        "name": name,
        "text": text,
        "text_override": None,
        "show": show,
        "colour": "#FFFFFF",
        "stroke_colour": "#000000",
        "alignment": "middle",
        "family": "Liberation Sans",
        "style": "Regular",
        "size": 16,
        "stroke_size": 3,
        "underline": False,
    }


def make_opendeck_action(
    manifest_action: dict[str, Any],
    manifest_pi: str,
    plugin_dir: str,
    plugin_folder: str,
) -> dict[str, Any]:
    icon = resolve_rel_icon(plugin_dir, plugin_folder, str(manifest_action.get("Icon") or ""))
    pi_rel = str(manifest_action.get("PropertyInspectorPath") or manifest_pi or "")
    pi_path = f"plugins/{plugin_folder}/{pi_rel}" if pi_rel else ""

    states: list[dict[str, Any]] = []
    for st in manifest_action.get("States") or [{"Image": "actionDefaultImage"}]:
        raw_img = str(st.get("Image") or "actionDefaultImage")
        img = icon if raw_img == "actionDefaultImage" else resolve_rel_icon(plugin_dir, plugin_folder, raw_img)
        states.append(
            make_action_state(
                image=img,
                name=str(st.get("Name") or ""),
                text=str(st.get("Title") or ""),
                show=bool(st.get("ShowTitle", True)),
            )
        )

    return {
        "name": str(manifest_action.get("Name") or ""),
        "uuid": str(manifest_action.get("UUID") or ""),
        "plugin": plugin_folder,
        "tooltip": str(manifest_action.get("Tooltip") or ""),
        "icon": icon,
        "disable_automatic_states": bool(manifest_action.get("DisableAutomaticStates", False)),
        "visible_in_action_list": bool(manifest_action.get("VisibleInActionsList", True)),
        "supported_in_multi_actions": bool(manifest_action.get("SupportedInMultiActions", True)),
        "property_inspector": pi_path,
        "controllers": list(manifest_action.get("Controllers") or ["Keypad"]),
        "encoder": None,
        "states": states,
    }


def make_starterpack_switch_instance(
    pos: int,
    target_profile: str,
    label: str,
) -> dict[str, Any]:
    icon = f"plugins/{STARTERPACK_PLUGIN_FOLDER}/icons/switchProfile.png"
    state = make_action_state(image=icon, text=label, show=True)
    action = {
        "name": "Switch Profile",
        "uuid": STARTERPACK_SWITCH_UUID,
        "plugin": STARTERPACK_PLUGIN_FOLDER,
        "tooltip": "Switch the selected profile",
        "icon": icon,
        "disable_automatic_states": False,
        "visible_in_action_list": True,
        "supported_in_multi_actions": True,
        "property_inspector": f"plugins/{STARTERPACK_PLUGIN_FOLDER}/propertyInspector/switchProfile.html",
        "controllers": ["Keypad", "Encoder"],
        "encoder": None,
        "states": [make_action_state(image=icon, text="", show=True)],
    }
    return {
        "action": action,
        "context": f"Keypad.{pos}.0",
        "states": [state],
        "current_state": 0,
        "settings": {"profile": target_profile},
        "children": None,
    }


def make_disk_instance(
    action_def: dict[str, Any],
    pos: int,
    settings: dict[str, Any],
) -> dict[str, Any]:
    return {
        "action": action_def,
        "context": f"Keypad.{pos}.0",
        "states": [dict(st) for st in action_def["states"]],
        "current_state": 0,
        "settings": dict(settings),
        "children": None,
    }


def generate_opendeck_profiles(
    profile_archive: str,
    opendeck_plugin_dir: str,
    out_dir: str,
    group_name: str = "SC-RiceyStreamDeck",
    columns: int = 5,
    rows: int = 3,
    profile_name: str = "StarDeck MK2",
) -> list[str]:
    manifest_path = os.path.join(opendeck_plugin_dir, "manifest.json")
    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)
    manifest_pi = str(manifest.get("PropertyInspectorPath") or "")

    actions_by_uuid: dict[str, dict[str, Any]] = {}
    for a in manifest.get("Actions") or []:
        if isinstance(a, dict) and "UUID" in a:
            actions_by_uuid[a["UUID"]] = make_opendeck_action(
                a, manifest_pi, opendeck_plugin_dir, OPENDECK_PLUGIN_FOLDER
            )

    group_dir = os.path.join(out_dir, group_name)
    os.makedirs(group_dir, exist_ok=True)
    written: list[str] = []
    total_keys = columns * rows

    # 1. Generate the dynamic auto-switching multi-page profile (`SC-RiceyStreamDeck/Auto.json`)
    auto_action = actions_by_uuid.get(AUTO_SLOT_UUID)
    if auto_action is None:
        raise ValueError(f"{AUTO_SLOT_UUID} missing from OpenDeck manifest.json")
    auto_keys: list[Any] = [None] * total_keys
    for r in range(rows):
        for c in range(columns):
            pos = r * columns + c
            auto_keys[pos] = make_disk_instance(
                auto_action,
                pos,
                {
                    "slot_col": c,
                    "slot_row": r,
                    "slot_profile": profile_name,
                },
            )
    auto_path = os.path.join(group_dir, "Auto.json")
    with open(auto_path, "w", encoding="utf-8") as fh:
        json.dump({"keys": auto_keys, "sliders": [], "infobars": []}, fh, indent=2)
        fh.write("\n")
    written.append(auto_path)
    print(f"[auto] {group_name}/Auto.json ({total_keys} auto-switching slots)")

    # 2. Generate individual editable page profiles using OpenDeck Starter Pack Switch Profile on page-nav
    with zipfile.ZipFile(profile_archive, "r") as zf:
        names = set(zf.namelist())
        manifests = sorted((n for n in names if n.endswith("manifest.json")), key=len)
        if not manifests:
            raise ValueError(f"No manifest.json found in {profile_archive}")

        root_manifest_name = manifests[0]
        root_dir = root_manifest_name[: -len("manifest.json")]
        root_manifest = json.loads(zf.read(root_manifest_name).decode("utf-8"))

        # First pass: collect ordered page manifests & names so 1-based `nav_page` integers resolve to names.
        page_entries: list[tuple[int, str, dict[str, Any]]] = []
        for page_idx, page_uuid in enumerate(root_manifest.get("Pages", {}).get("Pages", [])):
            pdir = page_directory(page_uuid)
            pm_name = f"{root_dir}Profiles/{pdir}/manifest.json"
            if pm_name not in names:
                print(f"warning: missing page manifest {pm_name}", file=sys.stderr)
                continue
            pm = json.loads(zf.read(pm_name).decode("utf-8"))
            page_name = str(pm.get("Name") or f"Page {page_idx + 1}").strip()
            page_entries.append((page_idx, page_name, pm))

        page_names = [name for _, name, _ in page_entries]

        for page_idx, page_name, pm in page_entries:
            keys_arr: list[Any] = [None] * total_keys
            placed = 0

            for ctrl in pm.get("Controllers", []):
                if ctrl.get("Type") not in (None, "Keypad"):
                    continue
                for coord_key, action_obj in sorted((ctrl.get("Actions") or {}).items()):
                    if "," not in coord_key or not isinstance(action_obj, dict):
                        continue
                    col_s, row_s = coord_key.split(",", 1)
                    col, row = int(col_s), int(row_s)
                    pos = row * columns + col
                    if not (0 <= pos < total_keys):
                        continue

                    uuid_val = str(action_obj.get("UUID") or "")
                    settings = dict(action_obj.get("Settings") or {})

                    if uuid_val == PAGE_NAV_UUID:
                        raw_target = settings.get("nav_page")
                        if isinstance(raw_target, int) and 1 <= raw_target <= len(page_names):
                            target_page = page_names[raw_target - 1]
                        elif isinstance(raw_target, str) and raw_target.strip().isdigit():
                            idx_1 = int(raw_target.strip())
                            target_page = page_names[idx_1 - 1] if 1 <= idx_1 <= len(page_names) else page_names[0]
                        elif isinstance(raw_target, str) and raw_target.strip():
                            target_page = raw_target.strip()
                        else:
                            target_page = page_names[0] if page_names else "Flight"
                        label = str(settings.get("nav_label") or target_page).upper()
                        keys_arr[pos] = make_starterpack_switch_instance(
                            pos=pos,
                            target_profile=f"{group_name}/{target_page}",
                            label=label,
                        )
                        placed += 1
                        continue

                    action_def = actions_by_uuid.get(uuid_val)
                    if action_def is None:
                        continue
                    keys_arr[pos] = make_disk_instance(action_def, pos, settings)
                    placed += 1

            out_path = os.path.join(group_dir, f"{page_name}.json")
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump({"keys": keys_arr, "sliders": [], "infobars": []}, fh, indent=2)
                fh.write("\n")
            written.append(out_path)
            print(f"[{page_idx}] {group_name}/{page_name}.json ({placed} keys)")

    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        default="upstream/com.cloudimperiumgames.stardeck.sdPlugin/profiles/StarDeck MK2.streamDeckProfile",
        help="Path to the generated .streamDeckProfile archive",
    )
    parser.add_argument(
        "--plugin-dir",
        default=f"opendeck/{OPENDECK_PLUGIN_FOLDER}",
        help="Path to the staged OpenDeck .sdPlugin directory",
    )
    parser.add_argument(
        "--out",
        default="opendeck/profiles",
        help="Output directory for generated OpenDeck profiles",
    )
    parser.add_argument("--group", default="SC-RiceyStreamDeck", help="OpenDeck profile folder name")
    parser.add_argument("--cols", type=int, default=5, help="Keypad columns")
    parser.add_argument("--rows", type=int, default=3, help="Keypad rows")
    parser.add_argument("--profile-name", default="StarDeck MK2", help="Bundled profile name for Auto slots")
    args = parser.parse_args()
    generate_opendeck_profiles(
        profile_archive=args.profile,
        opendeck_plugin_dir=args.plugin_dir,
        out_dir=args.out,
        group_name=args.group,
        columns=args.cols,
        rows=args.rows,
        profile_name=args.profile_name,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

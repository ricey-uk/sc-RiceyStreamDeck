#!/usr/bin/env python3
"""Generate OpenDeck DiskProfile JSON files (Auto multi-page + individual editable pages) for all Stream Deck models."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from typing import Any

_PAGE_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTVW"
_MAX_MANIFEST_BYTES = 2 * 1024 * 1024

OPENDECK_PLUGIN_FOLDER = "uk.ricey.sc-riceystreamdeck.sdPlugin"
STARTERPACK_PLUGIN_FOLDER = "com.amansprojects.starterpack.sdPlugin"
STARTERPACK_SWITCH_UUID = "com.amansprojects.starterpack.switchprofile"
AUTO_SLOT_UUID = "com.cloudimperiumgames.stardeck.auto-slot"
PAGE_NAV_UUID = "com.cloudimperiumgames.stardeck.page-nav"

# Complete Stream Deck model catalog matching upstream profiles.toml and OpenDeck's DiskProfile layout.
# touchpoints and infobars match OpenDeck's `elgato.rs` (`Kind::Neo` has 2 touchpoints + 1 infobar).
ALL_OPENDECK_MODELS: list[dict[str, Any]] = [
    {
        "id": "mk2",
        "archive": "StarDeck MK2.streamDeckProfile",
        "profile_name": "StarDeck MK2",
        "cols": 5,
        "rows": 3,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [],
    },
    {
        "id": "mini",
        "archive": "StarDeck Mini.streamDeckProfile",
        "profile_name": "StarDeck Mini",
        "cols": 3,
        "rows": 2,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [],
    },
    {
        "id": "xl",
        "archive": "StarDeck XL.streamDeckProfile",
        "profile_name": "StarDeck XL",
        "cols": 8,
        "rows": 4,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [],
    },
    {
        "id": "mobile",
        "archive": "StarDeck Mobile.streamDeckProfile",
        "profile_name": "StarDeck Mobile",
        "cols": 5,
        "rows": 3,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [],
    },
    {
        "id": "plus",
        "archive": "StarDeck Plus.streamDeckProfile",
        "profile_name": "StarDeck Plus",
        "cols": 4,
        "rows": 2,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [(0, 0), (1, 0), (2, 0), (3, 0)],
    },
    {
        "id": "neo",
        "archive": "StarDeck Neo.streamDeckProfile",
        "profile_name": "StarDeck Neo",
        "cols": 4,
        "rows": 2,
        "touchpoints": 2,
        "infobars": 1,
        "dial_positions": [],
    },
    {
        "id": "virtual",
        "archive": "StarDeck Virtual.streamDeckProfile",
        "profile_name": "StarDeck Virtual",
        "cols": 3,
        "rows": 4,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [],
    },
    {
        "id": "galleon",
        "archive": "StarDeck Galleon.streamDeckProfile",
        "profile_name": "StarDeck Galleon",
        "cols": 3,
        "rows": 4,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [(0, 0), (1, 0), (0, 1), (1, 1)],
    },
    {
        "id": "plus-xl",
        "archive": "StarDeck Plus XL.streamDeckProfile",
        "profile_name": "StarDeck Plus XL",
        "cols": 9,
        "rows": 4,
        "touchpoints": 0,
        "infobars": 0,
        "dial_positions": [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0), (5, 0)],
    },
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


def make_opendeck_encoder(
    raw_enc: dict[str, Any] | None,
    plugin_dir: str,
    plugin_folder: str,
) -> dict[str, Any] | None:
    if not isinstance(raw_enc, dict):
        return None
    enc_icon = resolve_rel_icon(plugin_dir, plugin_folder, str(raw_enc.get("Icon") or ""))
    td = raw_enc.get("TriggerDescription") if isinstance(raw_enc.get("TriggerDescription"), dict) else {}
    layout = str(raw_enc.get("layout") or "$X1")
    return {
        "icon": enc_icon,
        "stack_color": str(raw_enc.get("StackColor") or ""),
        "trigger_description": {
            "long_touch": str(td.get("LongTouch") or ""),
            "push": str(td.get("Push") or ""),
            "rotate": str(td.get("Rotate") or ""),
            "touch": str(td.get("Touch") or ""),
        },
        "background": str(raw_enc.get("background") or ""),
        "layout": layout,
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
        "encoder": make_opendeck_encoder(manifest_action.get("Encoder"), plugin_dir, plugin_folder),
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
    controller: str = "Keypad",
) -> dict[str, Any]:
    return {
        "action": action_def,
        "context": f"{controller}.{pos}.0",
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
    touchpoints: int = 0,
    infobars: int = 0,
    dial_positions: list[tuple[int, int]] | None = None,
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
    keypad_keys = columns * rows
    total_keys = keypad_keys + touchpoints
    dials = list(dial_positions or [])
    dial_index_by_coord = {coord: idx for idx, coord in enumerate(dials)}
    empty_infobars: list[Any] = [None] * infobars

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
                    "slot_controller": "Keypad",
                    "slot_col": c,
                    "slot_row": r,
                    "slot_profile": profile_name,
                },
                controller="Keypad",
            )
    auto_sliders: list[Any] = [None] * len(dials)
    for idx, (c, r) in enumerate(dials):
        auto_sliders[idx] = make_disk_instance(
            auto_action,
            idx,
            {
                "slot_controller": "Encoder",
                "slot_col": c,
                "slot_row": r,
                "slot_profile": profile_name,
            },
            controller="Encoder",
        )
    auto_path = os.path.join(group_dir, "Auto.json")
    with open(auto_path, "w", encoding="utf-8") as fh:
        json.dump({"keys": auto_keys, "sliders": auto_sliders, "infobars": empty_infobars}, fh, indent=2)
        fh.write("\n")
    written.append(auto_path)
    dial_note = f" + {len(dials)} dials" if dials else ""
    print(f"[auto] {group_name}/Auto.json ({keypad_keys} keys{dial_note}, profile={profile_name})")

    # 2. Generate individual editable page profiles using OpenDeck Starter Pack Switch Profile on page-nav
    with zipfile.ZipFile(profile_archive, "r") as zf:
        names = set(zf.namelist())
        manifests = sorted((n for n in names if n.endswith("manifest.json")), key=len)
        if not manifests:
            raise ValueError(f"No manifest.json found in {profile_archive}")

        root_manifest_name = manifests[0]
        root_dir = root_manifest_name[: -len("manifest.json")]
        root_manifest = _read_zip_json(zf, root_manifest_name)

        # First pass: collect ordered page manifests & names so 1-based `nav_page` integers resolve to names.
        page_entries: list[tuple[int, str, dict[str, Any]]] = []
        for page_idx, page_uuid in enumerate(root_manifest.get("Pages", {}).get("Pages", [])):
            pdir = page_directory(page_uuid)
            pm_name = f"{root_dir}Profiles/{pdir}/manifest.json"
            if pm_name not in names:
                print(f"warning: missing page manifest {pm_name}", file=sys.stderr)
                continue
            pm = _read_zip_json(zf, pm_name)
            page_name = _safe_page_stem(str(pm.get("Name") or ""), f"Page {page_idx + 1}")
            page_entries.append((page_idx, page_name, pm))

        page_names = [name for _, name, _ in page_entries]

        for page_idx, page_name, pm in page_entries:
            keys_arr: list[Any] = [None] * total_keys
            sliders_arr: list[Any] = [None] * len(dials)
            placed_keys = 0
            placed_dials = 0

            for ctrl in pm.get("Controllers", []):
                ctrl_type = ctrl.get("Type")
                actions = ctrl.get("Actions") or {}

                if ctrl_type == "Encoder":
                    for coord_key, action_obj in sorted(actions.items()):
                        if "," not in coord_key or not isinstance(action_obj, dict):
                            continue
                        col_s, row_s = coord_key.split(",", 1)
                        col, row = int(col_s), int(row_s)
                        pos = dial_index_by_coord.get((col, row), col)
                        if not (0 <= pos < len(sliders_arr)):
                            continue
                        uuid_val = str(action_obj.get("UUID") or "")
                        action_def = actions_by_uuid.get(uuid_val)
                        if action_def is None:
                            continue
                        settings = dict(action_obj.get("Settings") or {})
                        sliders_arr[pos] = make_disk_instance(
                            action_def, pos, settings, controller="Encoder"
                        )
                        placed_dials += 1
                    continue

                if ctrl_type not in (None, "Keypad"):
                    continue

                for coord_key, action_obj in sorted(actions.items()):
                    if "," not in coord_key or not isinstance(action_obj, dict):
                        continue
                    col_s, row_s = coord_key.split(",", 1)
                    col, row = int(col_s), int(row_s)
                    pos = row * columns + col
                    if not (0 <= pos < keypad_keys):
                        continue

                    uuid_val = str(action_obj.get("UUID") or "")
                    settings = dict(action_obj.get("Settings") or {})

                    if uuid_val == PAGE_NAV_UUID:
                        nav_kind = str(settings.get("nav_kind") or "tab").strip().lower()
                        raw_target = settings.get("nav_page")
                        if nav_kind == "next" and page_names:
                            target_page = page_names[(page_idx + 1) % len(page_names)]
                        elif nav_kind == "prev" and page_names:
                            target_page = page_names[(page_idx - 1) % len(page_names)]
                        elif nav_kind in ("home", "current") and page_names:
                            target_page = page_names[0]
                        elif nav_kind == "cycle" and page_names:
                            target_page = page_names[(page_idx + 1) % len(page_names)]
                        elif isinstance(raw_target, int) and 1 <= raw_target <= len(page_names):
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
                        placed_keys += 1
                        continue

                    action_def = actions_by_uuid.get(uuid_val)
                    if action_def is None:
                        continue
                    keys_arr[pos] = make_disk_instance(action_def, pos, settings, controller="Keypad")
                    placed_keys += 1

            out_path = os.path.join(group_dir, f"{page_name}.json")
            with open(out_path, "w", encoding="utf-8") as fh:
                json.dump({"keys": keys_arr, "sliders": sliders_arr, "infobars": empty_infobars}, fh, indent=2)
                fh.write("\n")
            written.append(out_path)
            d_txt = f", {placed_dials} dials" if placed_dials else ""
            print(f"[{page_idx}] {group_name}/{page_name}.json ({placed_keys} keys{d_txt})")

    return written


def generate_all_opendeck_profiles(
    profiles_dir: str,
    opendeck_plugin_dir: str,
    out_root: str,
    group_name: str = "SC-RiceyStreamDeck",
) -> list[str]:
    written: list[str] = []
    for model in ALL_OPENDECK_MODELS:
        archive_path = os.path.join(profiles_dir, model["archive"])
        if not os.path.isfile(archive_path):
            print(f"warning: skipping missing archive {archive_path}", file=sys.stderr)
            continue
        model_out = os.path.join(out_root, model["id"])
        print(f"--- OpenDeck profiles: {model['id']} ({model['profile_name']}) ---")
        written.extend(
            generate_opendeck_profiles(
                profile_archive=archive_path,
                opendeck_plugin_dir=opendeck_plugin_dir,
                out_dir=model_out,
                group_name=group_name,
                columns=model["cols"],
                rows=model["rows"],
                profile_name=model["profile_name"],
                touchpoints=model["touchpoints"],
                infobars=model["infobars"],
                dial_positions=model["dial_positions"],
            )
        )
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate OpenDeck profiles for all 9 Stream Deck models into <out>/<model_id>/<group>/",
    )
    parser.add_argument(
        "--profiles-dir",
        default="upstream/com.cloudimperiumgames.stardeck.sdPlugin/profiles",
        help="Directory containing generated .streamDeckProfile archives (used with --all)",
    )
    parser.add_argument(
        "--profile",
        default="upstream/com.cloudimperiumgames.stardeck.sdPlugin/profiles/StarDeck MK2.streamDeckProfile",
        help="Path to a single .streamDeckProfile archive",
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
    parser.add_argument("--cols", type=int, default=5, help="Keypad columns (single-profile mode)")
    parser.add_argument("--rows", type=int, default=3, help="Keypad rows (single-profile mode)")
    parser.add_argument("--profile-name", default="StarDeck MK2", help="Bundled profile name for Auto slots")
    args = parser.parse_args()
    if args.all:
        generate_all_opendeck_profiles(
            profiles_dir=args.profiles_dir,
            opendeck_plugin_dir=args.plugin_dir,
            out_root=args.out,
            group_name=args.group,
        )
    else:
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

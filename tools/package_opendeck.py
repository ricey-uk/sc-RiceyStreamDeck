#!/usr/bin/env python3
"""Package the native Linux sc-streamdeck binary & assets into an OpenDeck .sdPlugin bundle and .streamDeckPlugin archive."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import zipfile
from typing import Any

OPENDECK_PLUGIN_DIRNAME = "uk.ricey.sc-riceystreamdeck.sdPlugin"
OPENDECK_PLUGIN_UUID = "uk.ricey.sc-riceystreamdeck"
AUTO_SLOT_UUID = "com.cloudimperiumgames.stardeck.auto-slot"


def build_opendeck_manifest(upstream_manifest: dict[str, Any]) -> dict[str, Any]:
    manifest = dict(upstream_manifest)
    manifest["Name"] = "SC-RiceyStreamDeck"
    manifest["Author"] = "ricey-uk"
    manifest["UUID"] = OPENDECK_PLUGIN_UUID
    manifest["Category"] = "SC-RiceyStreamDeck"
    manifest["Description"] = (
        "Unofficial native Linux Star Citizen telemetry & action plugin for OpenDeck "
        "(built from cig-oss/sc-stardeck-plugin). Not endorsed by Cloud Imperium Games."
    )
    manifest["Icon"] = "imgs/ricey_plugin"
    manifest["CategoryIcon"] = "imgs/ricey_category"
    manifest["OS"] = [{"Platform": "linux"}]
    manifest.pop("CodePathWin", None)
    manifest.pop("CodePathMac", None)
    manifest["CodePathLin"] = "sc-streamdeck"
    manifest["CodePaths"] = {
        "x86_64-unknown-linux-gnu": "sc-streamdeck",
    }

    actions = list(manifest.get("Actions") or [])
    if not any(isinstance(a, dict) and a.get("UUID") == AUTO_SLOT_UUID for a in actions):
        # Declare 5 states + DisableAutomaticStates so StateToggle (states 0..4) never hits
        # OpenDeck's state index bounds check when hot-swapped into an Auto Page Slot.
        auto_states = [
            {"Image": "imgs/key/page-nav-0", "Name": name, "ShowTitle": False}
            for name in ("Default", "Off", "On", "Deploying", "Retracting")
        ]
        actions.append(
            {
                "UUID": AUTO_SLOT_UUID,
                "Name": "Auto Page Slot",
                "Tooltip": (
                    "Dynamic multi-page slot: automatically switches between Star Citizen pages "
                    "for your Stream Deck model inside OpenDeck."
                ),
                "Icon": "imgs/actions/page-nav",
                "Controllers": ["Keypad", "Encoder"],
                "SupportedInMultiActions": False,
                "DisableAutomaticStates": True,
                "Encoder": {
                    "layout": "layouts/instruments.json",
                    "Icon": "imgs/key/encoder-instruments",
                    "StackColor": "#4a5f6d",
                    "TriggerDescription": {
                        "Push": "Activate / cycle dial",
                        "Rotate": "Adjust / cycle dial",
                        "Touch": "Tap dial strip",
                        "LongTouch": "Reset dial",
                    },
                },
                "States": auto_states,
            }
        )
    manifest["Actions"] = actions
    return manifest


def package_opendeck(
    bundle_src: str,
    binary_src: str,
    icon_svg_src: str,
    upstream_root: str,
    out_plugin_dir: str,
    out_archive_path: str | None = None,
) -> str:
    if not os.path.isfile(binary_src):
        raise FileNotFoundError(f"sc-streamdeck binary not found: {binary_src}")
    manifest_src = os.path.join(bundle_src, "manifest.json")
    if not os.path.isfile(manifest_src):
        raise FileNotFoundError(f"Generated manifest.json not found: {manifest_src}")

    if os.path.exists(out_plugin_dir):
        shutil.rmtree(out_plugin_dir)
    os.makedirs(out_plugin_dir, exist_ok=True)

    # Copy all generated bundle assets (imgs, layouts, profiles, propertyinspector, assistant)
    for entry in os.listdir(bundle_src):
        if entry == "manifest.json":
            continue
        src_path = os.path.join(bundle_src, entry)
        dst_path = os.path.join(out_plugin_dir, entry)
        if os.path.isdir(src_path):
            shutil.copytree(src_path, dst_path)
        else:
            shutil.copy2(src_path, dst_path)

    # Copy native Linux binary into the .sdPlugin root
    bin_dst = os.path.join(out_plugin_dir, "sc-streamdeck")
    shutil.copy2(binary_src, bin_dst)
    os.chmod(bin_dst, os.stat(bin_dst).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    # Copy custom non-CIG plugin/category icon per TRADEMARKS.md
    if os.path.isfile(icon_svg_src):
        imgs_dir = os.path.join(out_plugin_dir, "imgs")
        os.makedirs(imgs_dir, exist_ok=True)
        shutil.copy2(icon_svg_src, os.path.join(imgs_dir, "ricey_plugin.svg"))
        shutil.copy2(icon_svg_src, os.path.join(imgs_dir, "ricey_category.svg"))

    # Copy required upstream license & asset notices
    for src_rel, dst_name in [
        ("LICENSE", "UPSTREAM_LICENSE.md"),
        ("TRADEMARKS.md", "UPSTREAM_TRADEMARKS.md"),
        ("tools/sc-icons/LICENSE.md", "ASSET_LICENSE.md"),
        ("NOTICE", "NOTICE"),
    ]:
        p = os.path.join(upstream_root, src_rel)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(out_plugin_dir, dst_name))

    # Write OpenDeck Linux manifest.json
    with open(manifest_src, "r", encoding="utf-8") as fh:
        upstream_manifest = json.load(fh)
    opendeck_manifest = build_opendeck_manifest(upstream_manifest)
    with open(os.path.join(out_plugin_dir, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(opendeck_manifest, fh, indent=2)
        fh.write("\n")

    print(f"Staged OpenDeck plugin bundle: {out_plugin_dir} ({len(opendeck_manifest['Actions'])} actions)")

    if out_archive_path:
        os.makedirs(os.path.dirname(os.path.abspath(out_archive_path)), exist_ok=True)
        folder_name = os.path.basename(os.path.normpath(out_plugin_dir))
        with zipfile.ZipFile(out_archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for root, _dirs, files in os.walk(out_plugin_dir):
                for fname in sorted(files):
                    full = os.path.join(root, fname)
                    rel = os.path.relpath(full, out_plugin_dir)
                    arcname = f"{folder_name}/{rel.replace(os.sep, '/')}"
                    st = os.stat(full)
                    zi = zipfile.ZipInfo(arcname)
                    zi.external_attr = (stat.S_IMODE(st.st_mode) | stat.S_IFREG) << 16
                    with open(full, "rb") as rf:
                        zf.writestr(zi, rf.read(), compress_type=zipfile.ZIP_DEFLATED)
        print(f"Wrote OpenDeck archive: {out_archive_path}")

    return out_plugin_dir


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="Generated upstream .sdPlugin directory")
    parser.add_argument("--binary", required=True, help="Compiled Linux sc-streamdeck binary")
    parser.add_argument("--icon", required=True, help="Custom non-CIG SVG icon for plugin/category")
    parser.add_argument("--upstream", required=True, help="Upstream repo root (for license files)")
    parser.add_argument("--out-dir", required=True, help="Destination .sdPlugin folder")
    parser.add_argument("--out-archive", default="", help="Optional .streamDeckPlugin zip output path")
    args = parser.parse_args()
    package_opendeck(
        bundle_src=args.bundle,
        binary_src=args.binary,
        icon_svg_src=args.icon,
        upstream_root=args.upstream,
        out_plugin_dir=args.out_dir,
        out_archive_path=args.out_archive or None,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

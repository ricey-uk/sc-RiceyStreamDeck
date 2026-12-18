#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_NAME="uk.ricey.sc-riceystreamdeck.sdPlugin"
PLUGIN_SRC="$SCRIPT_DIR/$PLUGIN_NAME"
PROFILES_SRC="$SCRIPT_DIR/profiles/SC-RiceyStreamDeck"

if [[ ! -x "$PLUGIN_SRC/sc-streamdeck" || ! -f "$PLUGIN_SRC/manifest.json" ]]; then
  echo "Error: OpenDeck plugin bundle missing. Run ./build.sh first." >&2
  exit 1
fi

CONFIG_OVERRIDE=""
DEVICE_OVERRIDE=""
SKIP_PROFILES=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --config)
      CONFIG_OVERRIDE="${2:-}"
      shift 2
      ;;
    --device)
      DEVICE_OVERRIDE="${2:-}"
      shift 2
      ;;
    --plugin-only)
      SKIP_PROFILES=1
      shift
      ;;
    -h|--help)
      echo "Usage: $0 [--config <opendeck-config-dir>] [--device <device-id>] [--plugin-only]"
      echo "  --config       Override OpenDeck config directory (default: auto-detected)"
      echo "  --device       Install MK.2 profiles for a specific OpenDeck device ID (e.g. sd-DL30K1A71297)"
      echo "  --plugin-only  Install the .sdPlugin bundle without copying MK.2 profiles"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

detect_config_dir() {
  if [[ -n "$CONFIG_OVERRIDE" ]]; then
    echo "$CONFIG_OVERRIDE"
    return
  fi
  local xdg="${XDG_CONFIG_HOME:-$HOME/.config}"
  for cand in \
    "$xdg/opendeck" \
    "$HOME/.var/app/me.amankhanna.opendeck/config/opendeck" \
    "$HOME/.var/app/dev.opendeck.OpenDeck/config/opendeck" \
    "$xdg/com.amansprojects.opendeck"
  do
    if [[ -d "$cand" ]]; then
      echo "$cand"
      return
    fi
  done
  echo "$xdg/opendeck"
}

OPENDECK_CFG="$(detect_config_dir)"
PLUGINS_DST="$OPENDECK_CFG/plugins"
PLUGIN_DST="$PLUGINS_DST/$PLUGIN_NAME"

mkdir -p "$PLUGINS_DST"
rm -rf "$PLUGIN_DST"
cp -a "$PLUGIN_SRC" "$PLUGIN_DST"

echo "Installed SC-RiceyStreamDeck OpenDeck plugin to:"
echo "  Plugin:   $PLUGIN_DST"

if [[ "$SKIP_PROFILES" -eq 0 && -d "$PROFILES_SRC" ]]; then
  PROFILES_ROOT="$OPENDECK_CFG/profiles"
  installed_any=0

  install_for_device() {
    local dev_dir="$1"
    local dst="$dev_dir/SC-RiceyStreamDeck"
    mkdir -p "$dst"
    cp "$PROFILES_SRC"/*.json "$dst/"
    echo "  Profiles: $dst/{Auto,Flight,Ship,On Foot,Social,Mining,Salvage,Scanning}.json"
    installed_any=1
  }

  if [[ -n "$DEVICE_OVERRIDE" ]]; then
    install_for_device "$PROFILES_ROOT/$DEVICE_OVERRIDE"
  elif [[ -d "$PROFILES_ROOT" ]]; then
    shopt -s nullglob
    for dev_dir in "$PROFILES_ROOT"/*; do
      if [[ -d "$dev_dir" ]]; then
        install_for_device "$dev_dir"
      fi
    done
  fi

  if [[ "$installed_any" -eq 0 ]]; then
    echo ""
    echo "Note: No OpenDeck device folders found under $PROFILES_ROOT yet."
    echo "      Launch OpenDeck once with your Stream Deck attached, then re-run:"
    echo "        ./opendeck/install.sh"
    echo "      (or pass --device <your-device-id>)."
  fi
fi

echo ""
echo "Restart OpenDeck and select profile:"
echo "  • 'SC-RiceyStreamDeck/Auto'   — full automatic + manual multi-page switching (all 7 MK.2 pages)"
echo "  • 'SC-RiceyStreamDeck/Flight' — individual editable MK.2 pages with native Switch Profile buttons"

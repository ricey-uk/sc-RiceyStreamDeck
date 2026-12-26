#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_NAME="uk.ricey.sc-riceystreamdeck.sdPlugin"
PLUGIN_SRC="$SCRIPT_DIR/$PLUGIN_NAME"
PROFILES_ROOT_SRC="$SCRIPT_DIR/profiles"

if [[ ! -x "$PLUGIN_SRC/sc-streamdeck" || ! -f "$PLUGIN_SRC/manifest.json" ]]; then
  echo "Error: OpenDeck plugin bundle missing. Run ./build.sh first." >&2
  exit 1
fi

CONFIG_OVERRIDE=""
DEVICE_OVERRIDE=""
MODEL_OVERRIDE="auto"
SKIP_PROFILES=0
RESET_PROFILES=0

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
    --model)
      MODEL_OVERRIDE="${2:-}"
      shift 2
      ;;
    --plugin-only)
      SKIP_PROFILES=1
      shift
      ;;
    --reset-profiles)
      RESET_PROFILES=1
      shift
      ;;
    -h|--help)
      echo "Usage: $0 [--config <opendeck-config-dir>] [--device <device-id>] [--model <auto|mk2|mini|xl|plus|neo|plus-xl|galleon|virtual|mobile>] [--plugin-only] [--reset-profiles]"
      echo "  --config          Override OpenDeck config directory (default: auto-detected)"
      echo "  --device          Install profiles for a specific OpenDeck device ID (e.g. sd-DL30K1A71297)"
      echo "  --model           Stream Deck model (default: auto-detected from each device's Default.json)"
      echo "  --plugin-only     Install the .sdPlugin bundle without copying profiles"
      echo "  --reset-profiles  Overwrite existing user-edited SC-RiceyStreamDeck profiles with factory defaults"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

case "$MODEL_OVERRIDE" in
  auto|mk2|mini|xl|mobile|plus|neo|virtual|galleon|plus-xl) ;;
  *)
    echo "Error: unsupported --model '$MODEL_OVERRIDE'. Expected one of: auto, mk2, mini, xl, mobile, plus, neo, virtual, galleon, plus-xl" >&2
    exit 1
    ;;
esac

if [[ -n "$DEVICE_OVERRIDE" ]]; then
  if [[ "$DEVICE_OVERRIDE" == *"/"* || "$DEVICE_OVERRIDE" == *"\\"* || "$DEVICE_OVERRIDE" == *".."* ]]; then
    echo "Error: invalid --device '$DEVICE_OVERRIDE' (must be a single device folder name)" >&2
    exit 1
  fi
fi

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

detect_device_model() {
  local dev_dir="$1"
  if [[ "$MODEL_OVERRIDE" != "auto" ]]; then
    echo "$MODEL_OVERRIDE"
    return
  fi
  python3 - "$dev_dir" <<'PY'
import glob, json, os, sys

dev_dir = sys.argv[1]
candidates = [os.path.join(dev_dir, "Default.json")] + sorted(glob.glob(os.path.join(dev_dir, "*.json")))
for path in candidates:
    if not os.path.isfile(path):
        continue
    try:
        data = json.load(open(path, "r", encoding="utf-8"))
    except Exception:
        continue
    if not isinstance(data, dict):
        continue
    keys = len(data.get("keys") or [])
    sliders = len(data.get("sliders") or [])
    mapping = {
        (15, 0): "mk2",
        (6, 0): "mini",
        (32, 0): "xl",
        (8, 4): "plus",
        (10, 0): "neo",
        (8, 0): "neo",
        (36, 6): "plus-xl",
        (12, 4): "galleon",
        (12, 0): "virtual",
    }
    if (keys, sliders) in mapping:
        print(mapping[(keys, sliders)])
        raise SystemExit(0)
print("mk2")
PY
}

OPENDECK_CFG="$(detect_config_dir)"
PLUGINS_DST="$OPENDECK_CFG/plugins"
PLUGIN_DST="$PLUGINS_DST/$PLUGIN_NAME"

mkdir -p "$PLUGINS_DST"
rm -rf "$PLUGIN_DST"
cp -a "$PLUGIN_SRC" "$PLUGIN_DST"

echo "Installed SC-RiceyStreamDeck OpenDeck plugin to:"
echo "  Plugin:   $PLUGIN_DST"

if [[ "$SKIP_PROFILES" -eq 0 && -d "$PROFILES_ROOT_SRC" ]]; then
  PROFILES_ROOT="$OPENDECK_CFG/profiles"
  installed_any=0

  install_for_device() {
    local dev_dir="$1"
    local model
    model="$(detect_device_model "$dev_dir")"
    local src="$PROFILES_ROOT_SRC/$model/SC-RiceyStreamDeck"
    if [[ ! -d "$src" ]]; then
      echo "Warning: generated profiles for model '$model' not found at $src; run ./build.sh first." >&2
      return
    fi
    local dst="$dev_dir/SC-RiceyStreamDeck"
    mkdir -p "$dst"
    local copied=0
    local kept=0
    if [[ "$RESET_PROFILES" -eq 1 ]]; then
      rm -f "$dst"/*.json
      for src_file in "$src"/*.json; do
        cp "$src_file" "$dst/"
        copied=$((copied + 1))
      done
      echo "  Profiles: $dst (model: $model, reset $copied profile(s) to defaults)"
    else
      for src_file in "$src"/*.json; do
        local base
        base="$(basename "$src_file")"
        if [[ -f "$dst/$base" ]]; then
          kept=$((kept + 1))
        else
          cp "$src_file" "$dst/$base"
          copied=$((copied + 1))
        fi
      done
      if [[ "$kept" -gt 0 ]]; then
        echo "  Profiles: $dst (model: $model, added $copied, preserved $kept edited profile(s); pass --reset-profiles to restore defaults)"
      else
        echo "  Profiles: $dst (model: $model, installed $copied profile(s))"
      fi
    fi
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
    echo "      (or pass --device <your-device-id> --model <mk2|mini|xl|plus|neo|plus-xl|galleon|virtual|mobile>)."
  fi
fi

echo ""
echo "Restart OpenDeck and select profile:"
echo "  • 'SC-RiceyStreamDeck/Auto'   — full automatic + manual multi-page switching (picks up edits you make to Flight/Ship/On Foot/etc.)"
echo "  • 'SC-RiceyStreamDeck/Flight' — edit any individual page here; switch back to Auto to use your customized layout automatically"

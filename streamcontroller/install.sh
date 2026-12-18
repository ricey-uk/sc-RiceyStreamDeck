#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_SRC="$SCRIPT_DIR/uk_ricey_SCRiceyStreamDeck"
PAGES_SRC="$SCRIPT_DIR/pages"

if [[ ! -x "$PLUGIN_SRC/bin/sc-streamdeck" || ! -f "$PLUGIN_SRC/bundle/manifest.json" ]]; then
  echo "Error: staged binary or bundle missing. Run ./build.sh first." >&2
  exit 1
fi

FLATPAK_DATA="$HOME/.var/app/com.core447.StreamController/data"
NATIVE_DATA="${XDG_DATA_HOME:-$HOME/.local/share}/StreamController"

if [[ -d "$FLATPAK_DATA" ]]; then
  SC_DATA="$FLATPAK_DATA"
elif [[ -d "$NATIVE_DATA" ]]; then
  SC_DATA="$NATIVE_DATA"
else
  SC_DATA="$FLATPAK_DATA"
fi

PLUGIN_DST="$SC_DATA/plugins/uk_ricey_SCRiceyStreamDeck"
PAGES_DST="$SC_DATA/pages"

mkdir -p "$SC_DATA/plugins" "$PAGES_DST"
rm -rf "$PLUGIN_DST"
cp -a "$PLUGIN_SRC" "$PLUGIN_DST"
find "$PLUGIN_DST" -type d -name "__pycache__" -exec rm -rf {} +

echo "Installed SC-RiceyStreamDeck plugin to:"
echo "  Plugin: $PLUGIN_DST"
echo "  Pages:"
shopt -s nullglob
for page in "$PAGES_SRC"/*.json; do
  base="$(basename "$page")"
  cp "$page" "$PAGES_DST/$base"
  echo "          $PAGES_DST/$base"
done
echo ""
echo "Restart StreamController and select 'SC-RiceyStreamDeck - Flight' on your Stream Deck MK.2."

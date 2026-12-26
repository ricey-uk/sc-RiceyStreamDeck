#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PLUGIN_SRC="$SCRIPT_DIR/uk_ricey_SCRiceyStreamDeck"
PAGES_SRC="$SCRIPT_DIR/pages"

if [[ ! -x "$PLUGIN_SRC/bin/sc-streamdeck" || ! -f "$PLUGIN_SRC/bundle/manifest.json" ]]; then
  echo "Error: staged binary or bundle missing. Run ./build.sh first." >&2
  exit 1
fi

DECK_MODEL="all"
DATA_OVERRIDE=""
SKIP_PAGES=0
RESET_PAGES=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --deck)
      DECK_MODEL="${2:-}"
      shift 2
      ;;
    --data-dir)
      DATA_OVERRIDE="${2:-}"
      shift 2
      ;;
    --plugin-only)
      SKIP_PAGES=1
      shift
      ;;
    --reset-pages)
      RESET_PAGES=1
      shift
      ;;
    -h|--help)
      echo "Usage: $0 [--deck <all|mk2|mini|xl|plus|neo|plus-xl|galleon|virtual|mobile>] [--data-dir <dir>] [--plugin-only] [--reset-pages]"
      echo "  --deck         Which Stream Deck model pages to install (default: all)"
      echo "  --data-dir     Override StreamController data directory"
      echo "  --plugin-only  Install only the plugin without copying generated pages"
      echo "  --reset-pages  Overwrite existing user-edited SC-RiceyStreamDeck pages with factory defaults"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
done

case "$DECK_MODEL" in
  all|mk2|mini|xl|mobile|plus|neo|virtual|galleon|plus-xl) ;;
  *)
    echo "Error: unsupported --deck '$DECK_MODEL'. Expected one of: all, mk2, mini, xl, mobile, plus, neo, virtual, galleon, plus-xl" >&2
    exit 1
    ;;
esac

FLATPAK_DATA="$HOME/.var/app/com.core447.StreamController/data"
NATIVE_DATA="${XDG_DATA_HOME:-$HOME/.local/share}/StreamController"

if [[ -n "$DATA_OVERRIDE" ]]; then
  SC_DATA="$DATA_OVERRIDE"
elif [[ -d "$FLATPAK_DATA" ]]; then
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

if [[ "$SKIP_PAGES" -eq 0 && -d "$PAGES_SRC" ]]; then
  echo "  Pages ($DECK_MODEL):"
  shopt -s nullglob
  if [[ "$DECK_MODEL" == "all" ]]; then
    deck_dirs=("$PAGES_SRC"/*)
  else
    deck_dirs=("$PAGES_SRC/$DECK_MODEL")
  fi

  copied=0
  kept=0
  for d in "${deck_dirs[@]}"; do
    [[ -d "$d" ]] || continue
    deck_name="$(basename "$d")"
    deck_copied=0
    deck_kept=0
    for page in "$d"/*.json; do
      base="$(basename "$page")"
      if [[ "$RESET_PAGES" -eq 0 && -f "$PAGES_DST/$base" ]]; then
        deck_kept=$((deck_kept + 1))
        kept=$((kept + 1))
      else
        cp "$page" "$PAGES_DST/$base"
        deck_copied=$((deck_copied + 1))
        copied=$((copied + 1))
      fi
    done
    if [[ "$deck_copied" -gt 0 || "$deck_kept" -gt 0 ]]; then
      if [[ "$deck_kept" -gt 0 ]]; then
        echo "          $deck_name: added $deck_copied, preserved $deck_kept edited page(s) -> $PAGES_DST"
      else
        echo "          $deck_name: $deck_copied page(s) -> $PAGES_DST"
      fi
    fi
  done

  if [[ "$copied" -eq 0 && "$kept" -eq 0 ]]; then
    echo "Warning: no generated pages found under $PAGES_SRC for '$DECK_MODEL'. Run ./build.sh first." >&2
  elif [[ "$kept" -gt 0 ]]; then
    echo "          (Pass --reset-pages to restore factory page layouts.)"
  fi
fi

echo ""
echo "Restart StreamController and select your deck's Flight page:"
echo "  • MK.2 / Original: 'SC-RiceyStreamDeck - Flight'"
echo "  • XL:              'SC-RiceyStreamDeck XL - Flight'"
echo "  • Mini / Plus / Neo / Plus XL / Galleon / Virtual / Mobile: 'SC-RiceyStreamDeck <Model> - Flight'"

#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UPSTREAM="$ROOT_DIR/upstream"
PATCHES_DIR="$ROOT_DIR/patches"
PLUGIN_DIR="$ROOT_DIR/streamcontroller/uk_ricey_SCRiceyStreamDeck"
BUNDLE_SRC="$UPSTREAM/com.cloudimperiumgames.stardeck.sdPlugin"
BUNDLE_DST="$PLUGIN_DIR/bundle"
BIN_DST="$PLUGIN_DIR/bin"

UPSTREAM_REPO="${SC_STARDECK_REPO:-https://github.com/cig-oss/sc-stardeck-plugin.git}"
UPSTREAM_REF="${SC_STARDECK_REF:-v1.0.1}"
PATCH_STAMP="$UPSTREAM/.sc-ricey-patched"

REGEN=0
OFFLINE=0
FRESH=0
REPATCH=0
for arg in "$@"; do
  case "$arg" in
    --regen) REGEN=1 ;;
    --offline) OFFLINE=1 ;;
    --fresh) FRESH=1 ;;
    --repatch) REPATCH=1 ;;
    -h|--help)
      echo "Usage: $0 [--regen] [--offline] [--repatch] [--fresh]"
      echo "  --regen    Force regenerating upstream art, manifest, and profiles via xtask"
      echo "  --offline  Pass --offline to cargo commands"
      echo "  --repatch  Reset upstream/ git checkout to $UPSTREAM_REF and re-apply patches/"
      echo "  --fresh    Delete upstream/ completely, re-clone $UPSTREAM_REF, and rebuild from scratch"
      exit 0
      ;;
  esac
done

apply_patches() {
  echo "==> Applying Linux, MK.2 legibility & OpenDeck patches..."
  shopt -s nullglob
  local patches=("$PATCHES_DIR"/*.patch)
  if [[ "${#patches[@]}" -eq 0 ]]; then
    echo "Warning: no patch files found in $PATCHES_DIR" >&2
    return
  fi
  for p in "${patches[@]}"; do
    echo "    -> $(basename "$p")"
    git -C "$UPSTREAM" apply --ignore-whitespace "$p"
  done
  date -u +"%Y-%m-%dT%H:%M:%SZ $UPSTREAM_REF" > "$PATCH_STAMP"
}

if [[ "$FRESH" -eq 1 ]]; then
  echo "==> Removing existing upstream/ directory..."
  rm -rf "$UPSTREAM"
fi

if [[ ! -d "$UPSTREAM" ]]; then
  echo "==> Cloning $UPSTREAM_REPO ($UPSTREAM_REF)..."
  git clone --depth 1 --branch "$UPSTREAM_REF" "$UPSTREAM_REPO" "$UPSTREAM"
  apply_patches
elif [[ "$REPATCH" -eq 1 ]]; then
  if [[ ! -d "$UPSTREAM/.git" ]]; then
    echo "Error: $UPSTREAM is not a git checkout; run with --fresh instead." >&2
    exit 1
  fi
  echo "==> Resetting upstream/ to $UPSTREAM_REF and re-applying patches..."
  git -C "$UPSTREAM" reset --hard HEAD
  git -C "$UPSTREAM" clean -fd -e target -e com.cloudimperiumgames.stardeck.sdPlugin
  apply_patches
elif [[ -d "$UPSTREAM/.git" && ! -f "$PATCH_STAMP" ]]; then
  apply_patches
else
  echo "==> Using existing patched upstream/ checkout (pass --repatch or --fresh to reset)."
fi

CARGO_FLAGS=()
if [[ "$OFFLINE" -eq 1 ]]; then
  CARGO_FLAGS+=(--offline)
fi

if [[ "$REGEN" -eq 1 || ! -f "$BUNDLE_SRC/manifest.json" || ! -f "$BUNDLE_SRC/profiles/StarDeck MK2.streamDeckProfile" ]]; then
  echo "==> Generating upstream art bundle, manifest, and profiles..."
  (
    cd "$UPSTREAM"
    cargo build "${CARGO_FLAGS[@]}" -p xtask --bin xtask
    ./target/debug/xtask generate || true
    ./target/debug/xtask placeholder-art
    ./target/debug/xtask brand-art
    ./target/debug/xtask ann-art
    ./target/debug/xtask asset-art
    ./target/debug/xtask generate
  )
else
  echo "==> Upstream bundle already generated (pass --regen to rebuild art)."
fi

echo "==> Building native Linux sc-streamdeck (release)..."
(
  cd "$UPSTREAM"
  cargo build "${CARGO_FLAGS[@]}" --release -p sc-streamdeck --bin sc-streamdeck
)

echo "==> Staging binary, bundle, and required license notices..."
rm -rf "$BIN_DST" "$BUNDLE_DST"
mkdir -p "$BIN_DST" "$BUNDLE_DST"
cp "$UPSTREAM/target/release/sc-streamdeck" "$BIN_DST/sc-streamdeck"
chmod +x "$BIN_DST/sc-streamdeck"
cp -a "$BUNDLE_SRC/." "$BUNDLE_DST/"

# Preserve CIG license & asset notice inside the staged bundle as required by upstream licenses.
cp "$UPSTREAM/LICENSE" "$BUNDLE_DST/UPSTREAM_LICENSE.md"
cp "$UPSTREAM/TRADEMARKS.md" "$BUNDLE_DST/UPSTREAM_TRADEMARKS.md"
if [[ -f "$UPSTREAM/tools/sc-icons/LICENSE.md" ]]; then
  cp "$UPSTREAM/tools/sc-icons/LICENSE.md" "$BUNDLE_DST/ASSET_LICENSE.md"
fi
if [[ -f "$UPSTREAM/NOTICE" ]]; then
  cp "$UPSTREAM/NOTICE" "$BUNDLE_DST/NOTICE"
fi

echo "==> Generating StreamController pages for all Stream Deck models..."
rm -rf "$ROOT_DIR/streamcontroller/pages"
python3 "$ROOT_DIR/tools/generate_pages.py" \
  --all \
  --profiles-dir "$BUNDLE_DST/profiles" \
  --out "$ROOT_DIR/streamcontroller/pages"

echo "==> Packaging OpenDeck Linux plugin bundle & all Stream Deck profiles..."
OPENDECK_PLUGIN_DIR="$ROOT_DIR/opendeck/uk.ricey.sc-riceystreamdeck.sdPlugin"
python3 "$ROOT_DIR/tools/package_opendeck.py" \
  --bundle "$BUNDLE_SRC" \
  --binary "$UPSTREAM/target/release/sc-streamdeck" \
  --icon "$PLUGIN_DIR/assets/icon.svg" \
  --upstream "$UPSTREAM" \
  --out-dir "$OPENDECK_PLUGIN_DIR" \
  --out-archive "$ROOT_DIR/dist/SC-RiceyStreamDeck.streamDeckPlugin"

rm -rf "$ROOT_DIR/opendeck/profiles"
python3 "$ROOT_DIR/tools/generate_opendeck_profiles.py" \
  --all \
  --profiles-dir "$BUNDLE_DST/profiles" \
  --plugin-dir "$OPENDECK_PLUGIN_DIR" \
  --out "$ROOT_DIR/opendeck/profiles"

echo ""
echo "Build complete!"
echo "  StreamController: ./streamcontroller/install.sh [--deck all|mk2|mini|xl|plus|neo|plus-xl|galleon|virtual|mobile]"
echo "  OpenDeck:         ./opendeck/install.sh [--model auto|mk2|mini|xl|plus|neo|plus-xl|galleon|virtual|mobile]"

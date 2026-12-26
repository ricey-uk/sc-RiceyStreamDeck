# SC-RiceyStreamDeck

An unofficial Linux **OpenDeck** and **StreamController 1.5+** plugin that runs the native Rust telemetry rendering engine from [cig-oss/sc-stardeck-plugin](https://github.com/cig-oss/sc-stardeck-plugin) (`v1.0.1`) for **Star Citizen 5.0+ LIVE** across **all Stream Deck models** (MK.2 / Original, Mini, XL, Stream Deck +, Neo, + XL, Mobile, Galleon 100 SD, and Virtual Stream Deck — including full dial/encoder support).

> **Disclaimer:** This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games. See [Licenses & trademarks](#licenses--trademarks) below for full legal details.

---

## Step-by-Step Installation Guide

Follow these steps in order if you are setting this up for the first time.

### Step 1: Install build prerequisites

You need `git`, `python3`, **Rust 1.95+**, `protoc` (Protocol Buffers compiler), a C compiler (to compile FreeType for key artwork generation), and either **[OpenDeck](https://github.com/nekename/opendeck)** or **StreamController 1.5+**.

- **Arch / CachyOS / EndeavourOS:**
  ```bash
  sudo pacman -S --needed git base-devel protobuf python rustup
  rustup default stable
  rustup update stable
  ```
- **Ubuntu / Debian / Pop!_OS / Linux Mint:**
  ```bash
  sudo apt update
  sudo apt install -y git build-essential pkg-config protobuf-compiler python3 curl
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  source "$HOME/.cargo/env"
  ```
- **Fedora / Bazzite / Nobara:**
  ```bash
  sudo dnf install -y git gcc gcc-c++ make protobuf-compiler python3 curl
  curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y
  source "$HOME/.cargo/env"
  ```

Verify Rust is `1.95.0` or newer:
```bash
rustc --version
```

### Step 2: Enable Star Citizen telemetry

1. Open (or create) `user.cfg` inside your Star Citizen `LIVE` (or `PTU`) folder — for example `~/Games/star-citizen/drive_c/Program Files/Roberts Space Industries/StarCitizen/LIVE/user.cfg` — and add:
   ```ini
   server.game.telemetry.enabled = 1
   server.game.telemetry.trigger.actions.enabled = 1
   ```
   Optional (enables FPS / debug readouts on the Game Status key):
   ```ini
   server.game.telemetry.debug.displayinfo = 1
   ```
2. If you launch Star Citizen with LUG-Helper (`sc-launch.sh`) or Lutris, ensure the gRPC environment variable is exported if your launcher script requires it:
   ```bash
   export GRPC_CLIENT_SERVER_ENABLED=true
   ```
3. `SC-RiceyStreamDeck` automatically reads your telemetry passphrase from `attributes.xml` inside `~/Games/star-citizen` (and other standard Wine/LUG/Lutris prefixes). You can also paste it manually from Star Citizen **Options → Comms** inside the plugin's settings panel.

### Step 3 *(Optional)*: Allow `/dev/uinput` access for custom keyboard shortcuts

All Star Citizen 5.0 game actions fire natively over gRPC (`TriggerGameAction`) without needing `/dev/uinput`. If you also use custom **Keyboard Shortcut** bindings on gauges/keys (such as the On Foot Health key's medpen `v` shortcut), grant your user `/dev/uinput` write access once and log out/back in:

```bash
sudo usermod -aG input "$USER"
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/99-uinput-sc-ricey.rules
sudo udevadm control --reload-rules
sudo udevadm trigger /dev/uinput
```

### Step 4: Clone and build

```bash
git clone https://github.com/ricey-uk/sc-RiceyStreamDeck.git
cd sc-RiceyStreamDeck
./build.sh
```

`./build.sh` automatically fetches `cig-oss/sc-stardeck-plugin` (`v1.0.1`) into the gitignored `upstream/` folder, applies the Linux & OpenDeck patches in `patches/`, compiles the native Linux `sc-streamdeck` binary, generates artwork & profiles for **all 9 Stream Deck models**, and stages **both** OpenDeck and StreamController targets. *(The first build takes a few minutes while Cargo compiles dependencies; subsequent builds are fast.)*

### Step 5: Install into OpenDeck and/or StreamController

#### Option A: OpenDeck (recommended for native Linux + automatic page switching)

1. Plug in your Stream Deck and **launch OpenDeck at least once** so it creates your device folder under `~/.config/opendeck/profiles/`.
2. Run the OpenDeck installer:
   ```bash
   ./opendeck/install.sh
   ```
   The installer automatically detects each attached Stream Deck model (`mk2`, `mini`, `xl`, `plus`, `neo`, `plus-xl`, `galleon`, `virtual`) from its OpenDeck `Default.json` layout and installs the matching profiles (including encoder/dial layouts for `+`, `+ XL`, and `Galleon`). You can also override the model or target device explicitly:
   ```bash
   ./opendeck/install.sh --model xl
   ./opendeck/install.sh --device <your-device-id> --model plus
   ```
   *(You can also import `dist/SC-RiceyStreamDeck.streamDeckPlugin` directly in OpenDeck's plugin manager.)*
3. **Restart OpenDeck** and select a profile from the dropdown:
   - **`SC-RiceyStreamDeck/Auto`** *(recommended)* — dynamic `Auto Page Slot` keys (and dials on `+` / `+ XL` / `Galleon`) that **automatically switch** pages based on live Star Citizen telemetry (**Flight, Ship, Ship Weapons, Ship IFCS, On Foot, Social, Mining, Salvage, Scanning** depending on your deck model) and also switch manually via Page Nav keys. Click any key in OpenDeck to open Global Plugin Settings (passphrase, demo mode, auto-switch rules, themes). **Automatically loads any edits you make to your individual `SC-RiceyStreamDeck/<Page>` profiles** (see [Customizing your pages](#customizing-your-pages) below).
   - **`SC-RiceyStreamDeck/Flight`** *(plus your model's other pages)* — individually editable page layouts where every button and dial is a standalone action configurable in OpenDeck's Property Inspector, using OpenDeck's built-in Starter Pack **Switch Profile** buttons. You can either use these pages manually or edit them as the source layouts for **`SC-RiceyStreamDeck/Auto`**.

#### Option B: StreamController 1.5+ (Flatpak or native)

1. Run the StreamController installer (installs pages for all Stream Deck models by default, or filter to one model with `--deck`):
   ```bash
   ./streamcontroller/install.sh
   # or install pages for a single model only:
   ./streamcontroller/install.sh --deck xl
   ```
2. **Restart StreamController** and select your deck's Flight page:
   - **MK.2 / Original:** `SC-RiceyStreamDeck - Flight`
   - **XL:** `SC-RiceyStreamDeck XL - Flight`
   - **Mini / Plus / Neo / Plus XL / Galleon / Virtual / Mobile:** `SC-RiceyStreamDeck <Model> - Flight`

### Step 6: Test without launching Star Citizen (Demo Mode)

- **OpenDeck:** Click any key on `SC-RiceyStreamDeck/Auto` (or any static page) to open its Property Inspector, scroll to **Demo Mode**, and enable **Fake Telemetry Data**.
- **StreamController:** Open **Plugin Settings → SC-RiceyStreamDeck** and set **Demo Mode** to **Fake Telemetry Data**.

All gauges, bars, annunciators, flight instruments, and encoder strips will animate immediately. Turn Demo Mode back **Off** before flying live.

### Customizing your pages

#### In OpenDeck (with automatic page switching!)

You can freely customize every page used by **`SC-RiceyStreamDeck/Auto`** directly in OpenDeck's editor — no JSON editing or OpenDeck restart required:

1. In OpenDeck's profile dropdown, switch from **`SC-RiceyStreamDeck/Auto`** to the page you want to customize (for example **`SC-RiceyStreamDeck/Flight`**, **`Ship`**, **`On Foot`**, **`Mining`**, **`Salvage`**, **`Scanning`**, or **`Social`**).
2. Edit the page however you like:
   - **Move, delete, or add** any StarDeck key or dial (Gauges, Toggles, Triggers, Annunciators, Flight Instruments, Encoders, custom keyboard shortcuts, etc.).
   - **Change key settings** in the Property Inspector (colours, gauge fields, labels, hold-to-confirm, shortcuts).
   - **Move, relabel, or add page navigation buttons** using either OpenDeck Starter Pack **Switch Profile** (pointing to `SC-RiceyStreamDeck/<PageName>`) or StarDeck's own **Page Nav** action — both work seamlessly for manual switching inside `Auto`.
3. Switch the profile dropdown back to **`SC-RiceyStreamDeck/Auto`**.
   - `Auto` detects your saved page files immediately and hot-swaps your customized layouts whenever Star Citizen switches context or you tap a page tab.
   - Any page file you haven't modified (or delete) falls back cleanly to the built-in default layout.

**Want a non-StarDeck button (like Discord Mute, OBS Record, or a Media key) while using `Auto`?**
- Because OpenDeck's `Auto Page Slot` keys belong to the StarDeck plugin, per-page hot-swapping applies to StarDeck actions and page-navigation buttons.
- To keep a third-party plugin button visible alongside `Auto`, replace one **`Auto Page Slot`** directly on the **`SC-RiceyStreamDeck/Auto`** profile with your Discord/OBS/system button — it will stay **pinned** in that spot across every auto-switched page!

#### In StreamController

StreamController switches directly between your saved `SC-RiceyStreamDeck - <Page>` pages, so any buttons, dials, or third-party actions you edit on any page take effect immediately.

#### Preserving edits when updating

Running `./opendeck/install.sh` or `./streamcontroller/install.sh` after a `git pull` **preserves all of your customized pages/profiles by default** (only installing the updated binary/plugin and any newly added pages). If you ever want to wipe your customizations and restore the factory layouts, pass `--reset-profiles` (OpenDeck) or `--reset-pages` (StreamController):

```bash
./opendeck/install.sh --reset-profiles
./streamcontroller/install.sh --reset-pages
```

### Updating later

```bash
cd sc-RiceyStreamDeck
git pull
./build.sh --repatch
./opendeck/install.sh          # preserves edited profiles (add --reset-profiles to restore defaults)
./streamcontroller/install.sh  # preserves edited pages (add --reset-pages to restore defaults)
```

Useful `./build.sh` flags:
- `./build.sh --repatch` — reset `upstream/` to `v1.0.1` and re-apply `patches/` (keeps Cargo's `target/` cache)
- `./build.sh --regen` — force regenerating art assets and `.streamDeckProfile` via `xtask`
- `./build.sh --fresh` — wipe `upstream/` and clone/build from scratch
- `./build.sh --offline` — pass `--offline` to Cargo commands once dependencies are cached

---

## Supported Stream Deck Models

| Model | Layout | Dials | Pages |
|---|---|---|---|
| Stream Deck MK.2 / Original (`mk2`) | 5×3 (15 keys) | — | Flight, Ship, On Foot, Social, Mining, Salvage, Scanning |
| Stream Deck Mini (`mini`) | 3×2 (6 keys) | — | Flight, Ship, On Foot, Social, Mining, Salvage, Scanning |
| Stream Deck XL (`xl`) | 8×4 (32 keys) | — | Flight, Ship, Ship Weapons, Ship IFCS, On Foot, Social, Mining, Salvage, Scanning |
| Stream Deck + (`plus`) | 4×2 (8 keys) | 4 | Flight, On Foot, Mining, Salvage, Scanning |
| Stream Deck Neo (`neo`) | 4×2 (8 keys + 2 touch + infobar) | — | Flight, Ship, On Foot, Social, Mining, Salvage, Scanning |
| Stream Deck + XL (`plus-xl`) | 9×4 (36 keys) | 6 | Flight, Ship, Ship Weapons, Ship IFCS, On Foot, Social, Mining, Salvage, Scanning |
| Galleon 100 SD (`galleon`) | 3×4 (12 keys) | 4 | Flight, Ship, On Foot, Social, Mining, Salvage, Scanning |
| Virtual Stream Deck (`virtual`) | 3×4 (12 keys) | — | Flight, Ship, On Foot, Social, Mining, Salvage, Scanning |
| Stream Deck Mobile (`mobile`) | 5×3 (15 keys) | — | Flight, Ship, On Foot, Social, Mining, Salvage, Scanning |

## How it works

Instead of rewriting CIG's gauges, annunciators, flight instruments, and gRPC client — and without redistributing CIG's upstream source or art in Git — `SC-RiceyStreamDeck`:
1. Fetches [cig-oss/sc-stardeck-plugin](https://github.com/cig-oss/sc-stardeck-plugin) (`v1.0.1`) locally during `./build.sh`, applies the 5 patches in `patches/`, compiles `sc-streamdeck` **natively for Linux**, and generates the official art/profile bundle via `xtask`.
2. **For OpenDeck:** packages the native Linux binary + assets as a standard `.sdPlugin` bundle (`uk.ricey.sc-riceystreamdeck.sdPlugin` & `dist/SC-RiceyStreamDeck.streamDeckPlugin`) with `CodePathLin` and native `pi.html` Property Inspector support, plus both the **`Auto`** dynamic multi-page profile (full automatic + manual switching across keys & dials) and individual editable profiles for all 9 Stream Deck models using OpenDeck's built-in Starter Pack `Switch Profile` button.
3. **For StreamController 1.5+:** runs a zero-dependency Python plugin (`uk_ricey_SCRiceyStreamDeck`) hosting a loopback `sd-protocol` WebSocket server, native GTK4/Adwaita quick settings, local web inspector (`pi.html`), dial/encoder support, and generated pages for all 9 Stream Deck models with automatic multi-deck context-aware page switching.
4. When running inside the StreamController **Flatpak**, spawns `sc-streamdeck` on the host via `flatpak-spawn --host --watch-bus` (avoiding glibc mismatches between host Arch/CachyOS and the Flatpak runtime, and letting `sc-streamdeck` inspect host processes).

## Patches applied to upstream (`patches/`)

Five small patches are applied automatically by `./build.sh` on top of `cig-oss/sc-stardeck-plugin` `v1.0.1`:
- **`0001-linux-wine-passphrase-discovery.patch`** (`crates/sc-streamdeck/src/game_install.rs`): `attributes.xml` lookup checks `SC_GAME_DIR` (optional setting) and common Wine/LUG/Lutris prefixes under `$HOME` (`~/Games/star-citizen/...`, `~/Games/StarCitizen/...`, `~/Games/rsi-launcher/...`, `~/.wine/...`), sorted by most recently modified profile.
- **`0002-linux-uinput-shortcuts.patch`** (`crates/sc-streamdeck/Cargo.toml`, `src/press.rs`): implements Linux keyboard shortcut injection via a persistent `/dev/uinput` virtual keyboard for custom shortcut keys (e.g. Health key medpen shortcut).
- **`0003-mk2-72px-legibility-tuning.patch`** (`crates/sc-streamdeck/src/{keys,render}/...`, `xtask/src/art/action.rs`): boosts condensed font sizing, small-label stroke weight, and glyph padding for crisp readability on 72×72 LCD keys.
- **`0004-opendeck-virtual-page-switching.patch`** (`crates/sc-streamdeck/Cargo.toml`, `src/lib.rs`, `src/deck.rs`, `src/profiles.rs`, `src/virtual_deck.rs`): adds the `Auto Page Slot` (`com.cloudimperiumgames.stardeck.auto-slot`) dynamic multi-page multiplexer (supporting both Keypad and Encoder slots across all 9 Stream Deck models, live-reloading user-edited OpenDeck page JSONs from `<opendeck-config>/profiles/<device>/SC-RiceyStreamDeck/`, mapping Starter Pack `Switch Profile` buttons back to `page-nav`, resolving cross-profile switches by page name, and validating profile/device names and file bounds) so OpenDeck gets full automatic context-aware + manual page switching with user-editable pages.
- **`0005-speed-gauge-meters-per-second.patch`** (`crates/sc-field-catalog/fields.toml`, `crates/sc-streamdeck/src/number.rs`, tests): reports the `speed` Gauge field in **m/s** (removing upstream's `3.6×` km/h multiplier) so the Stream Deck `SPEED` key matches Star Citizen's ship cockpit HUD, the Flight Instrument key, the Flight Dial, and SC-RiceyHUB.

## Pairing with SC-RiceyHUB (Optional)

`SC-RiceyStreamDeck` is designed to run cleanly alongside **[SC-RiceyHUB](https://github.com/ricey-uk/sc-RiceyHUB)** (Glass-Cockpit MFD, Desktop GPWS Voice Audio, VKB HOSAS Studio, RS Signature Decoder, UEX 2.0 Trade Finder, `Game.log` Ops, Refinery Timers, and KDE Plasma Wayland Overlay):
- Both tools connect concurrently to Star Citizen's local gRPC feed (`127.0.0.1:2942`) with no conflict.
- Install `SC-RiceyHUB`'s lightweight **`SC-RiceyHUB Ops & Overlay`** StreamController plugin to drag **Wayland Overlay Toggle**, **Session aUEC/hr**, **Combat K/D**, and **Refinery Countdown / `READY!`** keys directly onto any `SC-RiceyStreamDeck` page.

## Tests

```bash
python3 -m unittest discover -s tests
```

The test suite verifies loopback HTTP/WebSocket origin & host enforcement, XSS escaping, symlink/path-traversal confinement, installer argument validation, all 9 Stream Deck model profiles, and telemetry page-name resolution. It requires `loguru` and `pillow`.

## Licenses & trademarks

- Original code in this repository (StreamController bridge, OpenDeck packaging & profile generators, page generator, build/install scripts, and patch files) is licensed under the **MIT License** — see [LICENSE](LICENSE).
- Upstream `cig-oss/sc-stardeck-plugin` source fetched at build time into `upstream/` (not committed to this repository) is licensed under the **Star Citizen Developer Terms and Licence** — free, non-commercial Star Citizen projects only.
- Star Citizen icons, brand art, and `CIGGEOCON.otf` are under CIG's asset license (`tools/sc-icons/LICENSE.md`), copied into the locally staged plugin bundles by `./build.sh` as required.
- *Star Citizen*, *Roberts Space Industries*, *Cloud Imperium*, and *StarDeck* are trademarks of Cloud Imperium Games.

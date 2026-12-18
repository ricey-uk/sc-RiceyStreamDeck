# SC-RiceyStreamDeck

An unofficial Linux **OpenDeck** and **StreamController 1.5+** plugin that runs the native Rust telemetry rendering engine from [cig-oss/sc-stardeck-plugin](https://github.com/cig-oss/sc-stardeck-plugin) (`v1.0.1`) on Linux (targeting the 15-key Stream Deck MK.2 / Original, plus full dial/encoder support in OpenDeck).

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

### Step 2: Allow `/dev/uinput` access (for Star Citizen 4.x button presses)

On Star Citizen 4.x LIVE, the game's gRPC server streams live telemetry but does not yet expose 5.0's `TriggerGameAction` RPC, so button presses fall back to a virtual Linux keyboard via `/dev/uinput`. Grant your user access once:

```bash
sudo usermod -aG input "$USER"
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/99-uinput-sc-ricey.rules
sudo udevadm control --reload-rules
sudo udevadm trigger /dev/uinput
```

**Log out and log back in** (or reboot) so the `input` group takes effect.

### Step 3: Enable Star Citizen telemetry

1. Open (or create) `user.cfg` inside your Star Citizen `LIVE` (or `PTU`) folder — for example `~/Games/star-citizen/drive_c/Program Files/Roberts Space Industries/StarCitizen/LIVE/user.cfg` — and add:
   ```ini
   server.game.telemetry.enabled = 1
   server.game.telemetry.trigger.actions.enabled = 1
   ```
   Optional (enables FPS / debug readouts on the Game Status key):
   ```ini
   server.game.telemetry.debug.displayinfo = 1
   ```
2. If you launch Star Citizen with LUG-Helper (`sc-launch.sh`) or Lutris, make sure the gRPC environment variable is exported:
   ```bash
   export GRPC_CLIENT_SERVER_ENABLED=true
   ```
3. *(Star Citizen 5.0+ / passphrase-protected builds)*: `SC-RiceyStreamDeck` automatically reads your passphrase from `attributes.xml` inside `~/Games/star-citizen` (or other standard Wine/LUG/Lutris prefixes). You can also paste it manually from Star Citizen **Options → Comms** inside the plugin's settings panel.

### Step 4: Clone and build

```bash
git clone https://github.com/ricey-uk/sc-RiceyStreamDeck.git
cd sc-RiceyStreamDeck
./build.sh
```

`./build.sh` automatically fetches `cig-oss/sc-stardeck-plugin` (`v1.0.1`) into the gitignored `upstream/` folder, applies the Linux/4.x/OpenDeck patches in `patches/`, compiles the native Linux `sc-streamdeck` binary, generates the artwork & profiles, and stages **both** OpenDeck and StreamController bundles. *(The first build takes a few minutes while Cargo compiles dependencies; subsequent builds are fast.)*

### Step 5: Install into OpenDeck and/or StreamController

#### Option A: OpenDeck (recommended for native Linux + automatic page switching)

1. Plug in your Stream Deck and **launch OpenDeck at least once** so it creates your device folder under `~/.config/opendeck/profiles/`.
2. Run the OpenDeck installer:
   ```bash
   ./opendeck/install.sh
   ```
   *(You can also import `dist/SC-RiceyStreamDeck.streamDeckPlugin` directly in OpenDeck's plugin manager, or pass `--device <device-id>` / `--config <dir>` if you use a custom OpenDeck path.)*
3. **Restart OpenDeck** and select a profile from the dropdown:
   - **`SC-RiceyStreamDeck/Auto`** *(recommended)* — 15 dynamic `Auto Page Slot` keys that **automatically switch** between **Flight, Ship, On Foot, Social, Mining, Salvage, and Scanning** based on live Star Citizen telemetry (and also switch manually with the bottom-row Page Nav key). Click any key in OpenDeck to open Global Plugin Settings (passphrase, demo mode, auto-switch rules, themes).
   - **`SC-RiceyStreamDeck/Flight`** *(plus `Ship`, `On Foot`, `Social`, `Mining`, `Salvage`, `Scanning`)* — 7 individually editable static profiles where every button is a standalone action you can customise in OpenDeck's Property Inspector, using OpenDeck's built-in Starter Pack **Switch Profile** key on `(3,2)`. *(Note: automatic context switching only runs on `SC-RiceyStreamDeck/Auto`.)*

#### Option B: StreamController 1.5+ (Flatpak or native)

1. Run the StreamController installer:
   ```bash
   ./streamcontroller/install.sh
   ```
2. **Restart StreamController** and select **`SC-RiceyStreamDeck - Flight`** on your Stream Deck MK.2.

### Step 6: Test without launching Star Citizen (Demo Mode)

- **OpenDeck:** Click any key on `SC-RiceyStreamDeck/Auto` (or any static page) to open its Property Inspector, scroll to **Demo Mode**, and enable **Fake Telemetry Data**.
- **StreamController:** Open **Plugin Settings → SC-RiceyStreamDeck** and set **Demo Mode** to **Fake Telemetry Data**.

All gauges, bars, annunciators, and flight instruments will animate immediately. Turn Demo Mode back **Off** before flying live.

### Updating later

```bash
cd sc-RiceyStreamDeck
git pull
./build.sh --repatch
./opendeck/install.sh          # if using OpenDeck
./streamcontroller/install.sh  # if using StreamController
```

Useful `./build.sh` flags:
- `./build.sh --repatch` — reset `upstream/` to `v1.0.1` and re-apply `patches/` (keeps Cargo's `target/` cache)
- `./build.sh --regen` — force regenerating art assets and `.streamDeckProfile` via `xtask`
- `./build.sh --fresh` — wipe `upstream/` and clone/build from scratch
- `./build.sh --offline` — pass `--offline` to Cargo commands once dependencies are cached

---

## Customising 4.x fallback keybinds

Built-in defaults cover standard Star Citizen flight, ship, on-foot, mining, and salvage binds (landing gear `N`, ping `Tab`, coupled `C`, lights `L`, power `U`/`I`/`O`/`P`, doors `RAlt+O`, locks `RAlt+L`, ATC `LAlt+N`, quantum/master mode `B`, mobiGlas `F1`, starmap `F2`, flashlight `T`, etc.). To override or add any action (for example `v_operator_mode_cycle_forward` or emotes), create `~/.config/sc-ricey-streamdeck/keymap.json`:

```json
{
  "v_toggle_landing_system": "N",
  "v_invoke_ping": { "keys": "Tab", "hold_ms": 300 },
  "v_operator_mode_cycle_forward": "F4"
}
```

Changes are reloaded automatically without restarting OpenDeck or StreamController.

## How it works

Instead of rewriting CIG's gauges, annunciators, flight instruments, and gRPC client — and without redistributing CIG's upstream source or art in Git — `SC-RiceyStreamDeck`:
1. Fetches [cig-oss/sc-stardeck-plugin](https://github.com/cig-oss/sc-stardeck-plugin) (`v1.0.1`) locally during `./build.sh`, applies the 5 patches in `patches/`, compiles `sc-streamdeck` **natively for Linux**, and generates the official art/profile bundle via `xtask`.
2. **For OpenDeck:** packages the native Linux binary + assets as a standard `.sdPlugin` bundle (`uk.ricey.sc-riceystreamdeck.sdPlugin` & `dist/SC-RiceyStreamDeck.streamDeckPlugin`) with `CodePathLin` and native `pi.html` Property Inspector support, plus both the **`Auto`** dynamic multi-page profile (full automatic + manual switching across all 7 MK.2 pages) and **7 individual editable MK.2 profiles** using OpenDeck's built-in Starter Pack `Switch Profile` button.
3. **For StreamController 1.5+:** runs a zero-dependency Python plugin (`uk_ricey_SCRiceyStreamDeck`) hosting a loopback `sd-protocol` WebSocket server, native GTK4/Adwaita quick settings, local web inspector (`pi.html`), and 7 generated MK.2 pages with automatic context-aware page switching.
4. When running inside the StreamController **Flatpak**, spawns `sc-streamdeck` on the host via `flatpak-spawn --host --watch-bus` (avoiding glibc mismatches between host Arch/CachyOS and the Flatpak runtime, and letting `sc-streamdeck` inspect host processes).

## Patches applied to upstream (`patches/`)

Five small patches are applied automatically by `./build.sh` on top of `cig-oss/sc-stardeck-plugin` `v1.0.1`:
- **`0001-linux-wine-passphrase-discovery.patch`** (`crates/sc-streamdeck/src/game_install.rs`): `attributes.xml` lookup checks `SC_GAME_DIR` (optional setting) and common Wine/LUG/Lutris prefixes under `$HOME` (`~/Games/star-citizen/...`, `~/Games/StarCitizen/...`, `~/Games/rsi-launcher/...`, `~/.wine/...`), sorted by most recently modified profile.
- **`0002-sc4x-telemetry-fallback.patch`** (`crates/sc-telemetry-client/src/stream.rs`): if `ListTriggerableActions` returns gRPC `UNIMPLEMENTED` (Star Citizen 4.x LIVE exposes `TelemetryStream` without 5.0's action RPCs), the client falls back cleanly to streaming live telemetry instead of staying `OFFLINE`.
- **`0003-linux-uinput-and-4x-action-fallback.patch`** (`crates/sc-streamdeck/Cargo.toml`, `src/press.rs`, `src/keys/trigger.rs`): implements Linux shortcut injection via a persistent `/dev/uinput` virtual keyboard, and automatically falls back to sending Star Citizen's keybind when `TriggerGameAction` returns `UNIMPLEMENTED` on 4.x LIVE (on 5.0+, native `TriggerGameAction` runs first).
- **`0004-mk2-72px-legibility-tuning.patch`** (`crates/sc-streamdeck/src/{keys,render}/...`, `xtask/src/art/action.rs`): boosts condensed font sizing, small-label stroke weight, and glyph padding for crisp readability on the Stream Deck MK.2's physical 72×72 LCD keys.
- **`0005-opendeck-virtual-page-switching.patch`** (`crates/sc-streamdeck/Cargo.toml`, `src/lib.rs`, `src/deck.rs`, `src/profiles.rs`, `src/virtual_deck.rs`): adds the `Auto Page Slot` (`com.cloudimperiumgames.stardeck.auto-slot`) dynamic multi-page multiplexer so OpenDeck gets full automatic context-aware + manual page switching across all 7 MK.2 pages (since OpenDeck restricts `switchProfile` to its built-in Starter Pack).

## Pairing with SC-RiceyHUB (Optional)

`SC-RiceyStreamDeck` is designed to run cleanly alongside **[SC-RiceyHUB](https://github.com/ricey-uk/sc-RiceyHUB)** (Glass-Cockpit MFD, Desktop GPWS Voice Audio, VKB HOSAS Studio, RS Signature Decoder, UEX 2.0 Trade Finder, `Game.log` Ops, Refinery Timers, and KDE Plasma Wayland Overlay):
- Both tools connect concurrently to Star Citizen's local gRPC feed (`127.0.0.1:2942`) and use independent `/dev/uinput` virtual keyboards with no conflict.
- Install `SC-RiceyHUB`'s lightweight **`SC-RiceyHUB Ops & Overlay`** StreamController plugin to drag **Wayland Overlay Toggle**, **Session aUEC/hr**, **Combat K/D**, and **Refinery Countdown / `READY!`** keys directly onto any `SC-RiceyStreamDeck` page.

## Tests

```bash
python3 -m unittest discover -s tests
```

These start the plugin's loopback servers and check that requests from other websites (wrong `Origin` or `Host`) are refused. They need `loguru` and `pillow`.

## Licenses & trademarks

- Original code in this repository (StreamController bridge, OpenDeck packaging & profile generators, page generator, build/install scripts, and patch files) is licensed under the **MIT License** — see [LICENSE](LICENSE).
- Upstream `cig-oss/sc-stardeck-plugin` source fetched at build time into `upstream/` (not committed to this repository) is licensed under the **Star Citizen Developer Terms and Licence** — free, non-commercial Star Citizen projects only.
- Star Citizen icons, brand art, and `CIGGEOCON.otf` are under CIG's asset license (`tools/sc-icons/LICENSE.md`), copied into the locally staged plugin bundles by `./build.sh` as required.
- *Star Citizen*, *Roberts Space Industries*, *Cloud Imperium*, and *StarDeck* are trademarks of Cloud Imperium Games.

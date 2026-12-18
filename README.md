# SC-RiceyStreamDeck

An unofficial Linux **StreamController 1.5+** and **OpenDeck** plugin that runs the native Rust telemetry rendering engine from [cig-oss/sc-stardeck-plugin](https://github.com/cig-oss/sc-stardeck-plugin) (`v1.0.1`) on Linux (targeting the 15-key Stream Deck MK.2, plus full dial/encoder support in OpenDeck).

> **Disclaimer:** This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games.

## How it works

Instead of rewriting CIG's gauges, annunciators, flight instruments, and gRPC client — and without redistributing CIG's upstream source or art in Git — `SC-RiceyStreamDeck`:
1. Fetches [cig-oss/sc-stardeck-plugin](https://github.com/cig-oss/sc-stardeck-plugin) (`v1.0.1`) locally during `./build.sh`, applies the 5 patches in `patches/`, compiles `sc-streamdeck` **natively for Linux**, and generates the official art/profile bundle via `xtask`.
2. **For StreamController 1.5+:** runs a zero-dependency Python plugin (`uk_ricey_SCRiceyStreamDeck`) hosting a loopback `sd-protocol` WebSocket server, native GTK4/Adwaita quick settings, local web inspector (`pi.html`), and 7 generated MK.2 pages with automatic context-aware page switching.
3. **For OpenDeck:** packages the native Linux binary + assets as a standard `.sdPlugin` bundle (`uk.ricey.sc-riceystreamdeck.sdPlugin` & `dist/SC-RiceyStreamDeck.streamDeckPlugin`) with `CodePathLin` and native `pi.html` Property Inspector support, plus both an **`Auto`** dynamic multi-page profile (full automatic + manual switching across all 7 MK.2 pages) and **7 individual editable MK.2 profiles** using OpenDeck's built-in Starter Pack `Switch Profile` button.
4. When running inside the StreamController **Flatpak**, spawns `sc-streamdeck` on the host via `flatpak-spawn --host --watch-bus` (avoiding glibc mismatches between host Arch/CachyOS and the Flatpak runtime, and letting `sc-streamdeck` inspect host processes).

## Patches applied to upstream (`patches/`)

Five small patches are applied automatically by `./build.sh` on top of `cig-oss/sc-stardeck-plugin` `v1.0.1`:
- **`0001-linux-wine-passphrase-discovery.patch`** (`crates/sc-streamdeck/src/game_install.rs`): `attributes.xml` lookup checks `SC_GAME_DIR` (optional setting) and common Wine/LUG/Lutris prefixes under `$HOME` (`~/Games/star-citizen/...`, `~/Games/StarCitizen/...`, `~/Games/rsi-launcher/...`, `~/.wine/...`), sorted by most recently modified profile.
- **`0002-sc4x-telemetry-fallback.patch`** (`crates/sc-telemetry-client/src/stream.rs`): if `ListTriggerableActions` returns gRPC `UNIMPLEMENTED` (Star Citizen 4.x LIVE exposes `TelemetryStream` without 5.0's action RPCs), the client falls back cleanly to streaming live telemetry instead of staying `OFFLINE`.
- **`0003-linux-uinput-and-4x-action-fallback.patch`** (`crates/sc-streamdeck/Cargo.toml`, `src/press.rs`, `src/keys/trigger.rs`): implements Linux shortcut injection via a persistent `/dev/uinput` virtual keyboard, and automatically falls back to sending Star Citizen's keybind when `TriggerGameAction` returns `UNIMPLEMENTED` on 4.x LIVE (on 5.0+, native `TriggerGameAction` runs first).
- **`0004-mk2-72px-legibility-tuning.patch`** (`crates/sc-streamdeck/src/{keys,render}/...`, `xtask/src/art/action.rs`): boosts condensed font sizing, small-label stroke weight, and glyph padding for crisp readability on the Stream Deck MK.2's physical 72×72 LCD keys.
- **`0005-opendeck-virtual-page-switching.patch`** (`crates/sc-streamdeck/Cargo.toml`, `src/lib.rs`, `src/deck.rs`, `src/virtual_deck.rs`): adds the `Auto Page Slot` (`com.cloudimperiumgames.stardeck.auto-slot`) dynamic multi-page multiplexer so OpenDeck gets full automatic context-aware + manual page switching across all 7 MK.2 pages (since OpenDeck restricts `switchProfile` to its built-in Starter Pack).

### Customising 4.x fallback keybinds

Built-in defaults cover standard Star Citizen flight, ship, on-foot, mining, and salvage binds (landing gear `N`, ping `Tab`, coupled `C`, lights `L`, power `U`/`I`/`O`/`P`, doors `RAlt+O`, locks `RAlt+L`, ATC `LAlt+N`, quantum/master mode `B`, mobiGlas `F1`, starmap `F2`, flashlight `T`, etc.). To override or add any action (for example `v_operator_mode_cycle_forward` or emotes), create `~/.config/sc-ricey-streamdeck/keymap.json`:

```json
{
  "v_toggle_landing_system": "N",
  "v_invoke_ping": { "keys": "Tab", "hold_ms": 300 },
  "v_operator_mode_cycle_forward": "F4"
}
```

Changes are reloaded automatically without restarting StreamController.

## Pairing with SC-RiceyHUB (Optional)

`SC-RiceyStreamDeck` is designed to run cleanly alongside **[SC-RiceyHUB](https://github.com/ricey-uk/sc-RiceyHUB)** (Glass-Cockpit MFD, Desktop GPWS Voice Audio, VKB HOSAS Studio, RS Signature Decoder, UEX 2.0 Trade Finder, `Game.log` Ops, Refinery Timers, and KDE Plasma Wayland Overlay):
- Both tools connect concurrently to Star Citizen's local gRPC feed (`127.0.0.1:2942`) and use independent `/dev/uinput` virtual keyboards with no conflict.
- Install `SC-RiceyHUB`'s lightweight **`SC-RiceyHUB Ops & Overlay`** StreamController plugin to drag **Wayland Overlay Toggle**, **Session aUEC/hr**, **Combat K/D**, and **Refinery Countdown / `READY!`** keys directly onto any `SC-RiceyStreamDeck` page.

## Prerequisites

- `git`
- Rust 1.95+ (`cargo`, `rustc`)
- `protoc` (`protobuf-compiler`)
- A C compiler (for building `xtask`'s bundled FreeType when generating key art)
- StreamController 1.5+ (Flatpak or native) **and/or** [OpenDeck](https://github.com/nekename/opendeck)
- Linux `/dev/uinput` write access for your user (`input` group + udev rule) for 4.x keybind fallback

## Star Citizen setup

Enable the local telemetry service in your `LIVE` (or `PTU`) `user.cfg`:

```ini
server.game.telemetry.enabled = 1
server.game.telemetry.trigger.actions.enabled = 1
```

Optional (for FPS debug views on the Game Status key):

```ini
server.game.telemetry.debug.displayinfo = 1
```

By default, `SC-RiceyStreamDeck` reads your passphrase automatically from `attributes.xml` inside `~/Games/star-citizen`. You can also paste it manually from **Options > Comms** in the plugin's settings panel.

## Build & install

```bash
./build.sh
```

`./build.sh` automatically clones `cig-oss/sc-stardeck-plugin` (`v1.0.1`) into the gitignored `upstream/` folder, applies `patches/*.patch`, builds the native Linux binary + art bundle, and stages **both** StreamController and OpenDeck targets. Useful flags:
- `./build.sh --repatch` — reset `upstream/` to `v1.0.1` and re-apply `patches/` (keeps Cargo's `target/` cache)
- `./build.sh --regen` — force regenerating art assets and `.streamDeckProfile` via `xtask`
- `./build.sh --fresh` — wipe `upstream/` and clone/build from scratch

### StreamController 1.5+

```bash
./streamcontroller/install.sh
```

Restart StreamController and pick **`SC-RiceyStreamDeck - Flight`** on your Stream Deck MK.2.

### OpenDeck

```bash
./opendeck/install.sh
```

*(You can also import `dist/SC-RiceyStreamDeck.streamDeckPlugin` directly inside OpenDeck's plugin manager.)*

Restart OpenDeck and choose either:
- **`SC-RiceyStreamDeck/Auto`** — recommended: 15 dynamic `Auto Page Slot` keys that automatically switch between **Flight, Ship, On Foot, Social, Mining, Salvage, and Scanning** based on live Star Citizen telemetry (and also switch manually via the `(3,2)` Page Nav key). Click any key in OpenDeck to open Global Plugin Settings (passphrase, demo mode, auto-switch rules, themes).
- **`SC-RiceyStreamDeck/Flight`** *(and `Ship`, `On Foot`, `Social`, `Mining`, `Salvage`, `Scanning`)* — 7 individually editable profiles where every button is a standalone action configurable in OpenDeck's Property Inspector, using OpenDeck's native Starter Pack **Switch Profile** button on `(3,2)`.

### Testing without launching Star Citizen
Open **Plugin Settings → SC-RiceyStreamDeck** in StreamController and set **Demo Mode** to **Fake Telemetry Data** to see all gauges, bars, annunciators, and flight instruments animate immediately.

## Tests

```bash
python3 -m unittest discover -s tests
```

These start the plugin's loopback servers and check that requests from other websites (wrong `Origin` or `Host`) are refused. They need `loguru` and `pillow`.

## Licenses & trademarks

- Original code in this repository (StreamController bridge, page generator, build/install scripts, and patch files) is licensed under the **MIT License** — see [LICENSE](LICENSE).
- Upstream `cig-oss/sc-stardeck-plugin` source fetched at build time into `upstream/` (not committed to this repository) is licensed under the **Star Citizen Developer Terms and Licence** — free, non-commercial Star Citizen projects only.
- Star Citizen icons, brand art, and `CIGGEOCON.otf` are under CIG's asset license (`tools/sc-icons/LICENSE.md`), copied into the locally staged plugin bundle by `./build.sh` as required.
- *Star Citizen*, *Roberts Space Industries*, *Cloud Imperium*, and *StarDeck* are trademarks of Cloud Imperium Games.

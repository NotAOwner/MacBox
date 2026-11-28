# MacBox

MacBox launches the **Halfwave** compatibility runtime on Apple Silicon Macs.
It provides setup, dependency checks, persistent state and a small command-line
interface around an unchanged, pinned copy of Halfwave.

The runtime is [Halfwave / VIctory-macOS](https://github.com/halfwave50/VIctory-macOS-halfwave50)
at commit [`0351832aa7261733676bac721b9c564214d4b01b`](https://github.com/halfwave50/VIctory-macOS-halfwave50/commit/0351832aa7261733676bac721b9c564214d4b01b).
MacBox does not contain that engine's source, game files or redistributable runtime
bundles. Setup obtains the pinned engine separately on your Mac.

**Experimental software.** A successful build or launch does not establish playable
speed or reliable gameplay. See [validation](docs/validation.md) for the commands
actually run, their results and their limits. Performance reports from other Macs
are not measurements of your machine.

## Requirements

- An Apple Silicon Mac with Rosetta 2.
- Python 3.9 or later, Git, Rust/rustup and Apple's command-line tools.
- A prepared CrossOver Wine 26.3 build with Halfwave's patches and D3DMetal
  4.0 beta 3, obtained under their applicable terms.
- LLVM-MinGW 20261117 and DXC, supplied locally during setup.
- Your own game files, outside this repository.

The engine uses Windows x86-64 code under Wine and Rosetta, with graphics translated
through D3DMetal. The native Python launcher does not make the engine ARM64-native.
The current validation setup is an **M5 Max, 64 GB, macOS 27.2**; this does not
establish support for other macOS versions. See [validation](docs/validation.md)
for the actual results.

## Set up

The successor lives on `codex/macbox-successor`; `main` still contains the earlier
XCL implementation. Clone this branch, install Rust **1.98.1** and its Windows
target, then supply the prepared dependency directories and your game folder.
Setup does not install Rust or its target automatically.

```sh
git clone --branch codex/macbox-successor https://github.com/aykhanium/MacBox.git
cd MacBox
rustup toolchain install 1.98.1 --profile minimal
rustup target add --toolchain 1.98.1 x86_64-pc-windows-gnullvm
./macbox setup \
  --wine "/path/to/wine-cx" \
  --toolchain "/path/to/llvm-mingw" \
  --dxc "/path/to/dxc" \
  --game "/path/to/your/game"
./macbox doctor
./macbox build
```

To import existing Halfwave state on the first setup, also supply
`--state-from "/path/to/your/Halfwave-state"`. That directory must contain
`cache`, `data` and `wineprefix` folders; it is not necessarily the source checkout.
Close all Wine/game sessions first. Existing destination state is not replaced.
Keep the original installation until you have checked the imported state.

Setup keeps its engine checkout, dependencies and state under
`~/Library/Application Support/MacBox` by default. Set `MACBOX_HOME` or pass
`--home "/path/to/MacBox-state"` before the command to use another location outside
the repository. Configuration is stored there in `config.json`; copied dependencies
live in `runtime`. Moving or updating the launcher does not replace your saves.

MacBox's setup is its own dependency-staging command. It does not mean running
Halfwave's full `setup.sh`, which installs tools and builds Wine. Supply a prepared
Wine build with the required patches; an arbitrary Wine or CrossOver installation
is not an equivalent replacement.

## Play

```sh
./macbox run
```

After setup at the default state location, you can also double-click
**Play MacBox.command** in Finder.

The selected starting profile is **Series X, 1920×1080 output, render scale 0.5**.
Automatic Enter presses are disabled. These are launch settings; the engine
source remains unchanged. This is not a claim of identical performance across
machines, dependency versions or saved games.

Environment overrides such as `VICTORY_OUTPUT`, `VICTORY_RENDER_SCALE`,
`VICTORY_LOG` and `VICTORY_KEYS` are honored, including empty values. Use
`VICTORY_DIAGNOSTICS=1` with both `build` and `run` for a diagnostics build.

`./macbox run --dry-run` shows the launch command and environment without starting
the game. `doctor` checks source and staged runtime files without building or
launching; a successful check is not a gameplay test.

The engine's own command-line interface is available through:

```sh
./macbox engine -- --help
./macbox engine config
```

The separator passes option flags to Halfwave instead of the MacBox parser.
`run` and `engine` use Halfwave's launch scripts, which check/build the release
executable before starting Wine, even for an engine help or version command.

Run `./macbox --help` or a command's `--help` for its options. The source revision
is fixed deliberately: updating the launcher does not mean following Halfwave's
moving branch automatically.

## Check the launcher and engine

```sh
./macbox test
python3 -m unittest discover -s tests -v
```

These check the MacBox wrapper. Engine tests are separate:

```sh
./macbox test --engine
./macbox test --wine
```

`--engine` runs the native Cargo workspace tests; `--wine` runs the engine's tests
under Wine, including GPU checks where supported. Report unavailable hardware and
skipped tests separately. Neither command is a retail-game playthrough.

GitHub CI checks the Python wrapper and launcher shell syntax. It does not run
Wine, GPU tests or a game, and does not publish runtime bundles.

## Project history and attribution

The earlier MacBox implementation used XCL. Its history remains available through
commit [`1c3082b56d1aa2199105dfe37ae50f520639d34c`](https://github.com/aykhanium/MacBox/commit/1c3082b56d1aa2199105dfe37ae50f520639d34c)
under its original licenses. This branch removes the earlier implementation from
the working tree and adds the successor. It does not relicense historical files
or carry the earlier runtime modifications into Halfwave.
Old `xcl` commands and XCL-specific environment variables are not the new interface.

The new MacBox wrapper is **GPL-3.0-or-later**. Halfwave retains its own notices,
credits and license. Its asset policy excludes `bcpack-tables.bin` from the
repository license; referring to the upstream checkout does not resolve the
separate table-rights question. See [THIRD_PARTY.md](THIRD_PARTY.md).

MacBox is independent of the game publisher, Microsoft, Apple and CodeWeavers.
It grants no rights to game files or proprietary runtime components.

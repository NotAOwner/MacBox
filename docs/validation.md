# Validation — 28 November 2026

These are measurements from the local successor installation. They establish the
wrapper and pinned runtime checks below, not general game compatibility.

## Configuration

- Apple M5 Max, 64 GB unified memory; macOS 27.2 (26B123).
- Python 3.15.2; Rust 1.98.1; LLVM-MinGW 20261117-ucrt.
- Halfwave `0351832aa7261733676bac721b9c564214d4b01b`, unmodified tracked source.
- CrossOver Wine built from 26.3.0 source with the pinned Halfwave patches;
  D3DMetal 4.0 beta 3. Core Wine, D3DMetal and its DXC library match the originals.
- Series X, 1920×1080 output, render scale 0.5, info logging, empty
  `VICTORY_KEYS` (no scheduled Enter presses). No diagnostics feature enabled.
- Separate MacBox runtime, game state and test prefix. Game files stay external.

## Commands and results

| Command | Passed | Failed | Ignored | Result / scope |
|---|---:|---:|---:|---|
| `python3 -m unittest discover -s tests -v` | 37 | 0 | 0 | Wrapper tests; zero skipped |
| `./macbox test --engine` | 1008 | 0 | 21 | Native Rust workspace; no explicit runtime skip messages |
| `./macbox test --wine` | 1758 | 0 | 46 | Windows/Wine workspace; skip limitations below |

Both engine commands use `--locked --workspace --no-fail-fast -- --show-output`;
the Wine command goes through Halfwave's `tools/macos/test-wine.sh`. Counts are the
final summaries in each of 32 top-level Cargo suites. The nested HLE subprocess
summary is excluded from the Wine total. Native tests do not cover Windows-only
code; native repository policy checked 382 files successfully.

The final Wine run printed **310 skip messages across
131 test output blocks**. These include device and
permutation subcases inside passing tests, not that many wholly skipped tests.
Reasons include unavailable WARP/wave64 capabilities, optional console SDK and
FidelityFX tools, legacy compiler limitations, and test-specific settings being
off. Wine's policy test also lacked Git; the native policy check above ran.
The supplied PC DXC was explicitly configured for the final Wine run.

Other completed checks:

- `./macbox build`: fresh locked Windows release build, exit 0.
- `./macbox engine -- --version`: `victory 0.1.0`, exit 0.
- `./macbox engine config`: resolved the separate MacBox cache/data paths, exit 0.
- `./macbox engine gpu-check`: mesh shaders and Shader Model 6.6 supported, exit 0.
- `./macbox doctor`, `./macbox run --dry-run`, `git diff --check`,
  `bash -n macbox`, and `bash -n "Play MacBox.command"`: exit 0.

## State and launch check

Before launching, all 3,049 copied cache files and 11 data files matched their
original SHA-256 hashes. Copied prefix/cache/data files have no shared inodes with
the original installation. The original dirty MacBox checkout's 239 tracked and
untracked files also matched their pre-migration hashes; its history and local
changes were backed up separately and left in place.

`./macbox run` presented a 1920×1080 title texture and continued presenting frames
in a short startup/menu check. No panic or device-removal message appeared. It was
stopped deliberately with Ctrl-C (wrapper exit 130). A nonfatal Apple Neural Engine
compilation warning appeared; D3D12 initialization and presentation continued.

No input automation advanced the game. This was **not a controlled gameplay FPS
comparison**. Audio, controller behavior, gameplay saves and a full playthrough
were not revalidated. The earlier user's gameplay observation is separate evidence.
Matching source, settings and runtime components does not establish byte-identical
binaries: executable timestamps and source/debug paths changed in the new build.

Raw logs and run manifests remain local under MacBox's Application Support folder;
they contain personal paths and are not committed or uploaded. GitHub CI checks
only the Python wrapper and shell syntax, not the runtime or a game.

## AI use

Codex (GPT-6) implemented and reviewed the wrapper, migrated the active repository
layout, ran these checks and prepared this report. Halfwave engine source was not
modified. Test counts above were extracted from the actual completed logs.

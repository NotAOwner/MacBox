# Sources, dependencies and licenses

The new MacBox launcher is GPL-3.0-or-later; see [LICENSE](LICENSE). The GPL text
does not license separately owned external components.

| Component | Source / identity | Treatment |
|---|---|---|
| Halfwave | [halfwave50/VIctory-macOS-halfwave50](https://github.com/halfwave50/VIctory-macOS-halfwave50), commit `0351832aa7261733676bac721b9c564214d4b01b` | External source checkout. Workspace metadata declares GPL-3.0-or-later. Runtime source and scripts are unchanged; retain their notices and credits. |
| VIctory and VIctory for macOS | [Marvisak/VIctory](https://github.com/Marvisak/VIctory), [pragyaangaur/VIctory-macOS](https://github.com/pragyaangaur/VIctory-macOS) | Halfwave's upstream projects. Its README also credits the contributing forks; MacBox does not replace those credits. |
| CrossOver Wine 26.3 and Halfwave patches | [CodeWeavers source](https://www.codeweavers.com/crossover/source), Halfwave's `tools/macos/patches` at the pinned revision | User-supplied prepared runtime, copied locally during setup. No binaries or source bundle redistributed by MacBox. Retain the upstream component terms. |
| D3DMetal 4.0 beta 3 | Apple's Game Porting Toolkit | User-supplied proprietary component with separate terms. Not included in this repository or its releases. |
| Rosetta 2 | Apple | Installed separately on the user's Mac; not included. |
| LLVM-MinGW 20261117 | [mstorsjo/llvm-mingw](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261117) | User-supplied toolchain; its component licenses remain applicable. Not bundled. |
| DXC | [microsoft/DirectXShaderCompiler](https://github.com/microsoft/DirectXShaderCompiler) | User-supplied compiler directory. Its notices and component terms remain applicable; not bundled. |
| Rust 1.98.1, Python and Git | Their respective upstream projects | Build and launcher prerequisites, not bundled. |

## BCPack table exception

Halfwave's pinned [asset policy](https://github.com/halfwave50/VIctory-macOS-halfwave50/blob/0351832aa7261733676bac721b9c564214d4b01b/docs/asset-policy.md)
states that `crates/victory-formats/src/bcpack-tables.bin` is not its authors' work
and is excluded from its repository license. The decoder's software license does
not establish rights to that table data. MacBox does not vendor the file or publish
engine binaries containing it. Fetching the upstream project is not a claim that
the separate rights question has been resolved.

## Historical MacBox

The XCL-based implementation through commit
`1c3082b56d1aa2199105dfe37ae50f520639d34c` remains in Git history with its original
GPL-2.0-only license and attribution records. Its code is not incorporated into
the new wrapper. The new license does not retroactively relicense that history.

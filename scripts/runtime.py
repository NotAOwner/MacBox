"""Import a local Halfwave runtime without changing its source installation.

SPDX-License-Identifier: GPL-3.0-or-later
"""

import fcntl
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile


METAL = Path("lib/external/D3DMetal.framework/Versions/A")
REQUIRED = {
    "wine": ("bin/wine", "bin/wineserver", "lib/wine/x86_64-unix/ntdll.so",
             str(METAL / "D3DMetal"), str(METAL / "Resources/libdxcompiler.dylib")),
    "toolchain": ("bin/x86_64-w64-mingw32-clang", "bin/x86_64-w64-mingw32-ar",
                  "x86_64-w64-mingw32/bin/libunwind.dll"),
    "dxc": ("bin/x64/dxc.exe", "bin/x64/dxcompiler.dll", "bin/x64/dxil.dll"),
}


def _issues(roots, lock):
    issues = []
    for name, files in REQUIRED.items():
        for relative in files:
            path = roots[name] / relative
            if not path.is_file():
                issues.append(f"Missing runtime file: {path}")
            elif relative.startswith("bin/") and name != "dxc" and not os.access(path, os.X_OK):
                issues.append(f"Runtime tool is not executable: {path}")
    try:
        stamp = (roots["wine"] / ".victory-patches").read_text().strip()
        if stamp != lock["wine_patch_sha256"]:
            issues.append("Wine patch stamp differs from the pinned Halfwave patches")
    except OSError:
        issues.append("Wine patch stamp is missing")
    try:
        info = plistlib.loads((roots["wine"] / METAL / "Resources/Info.plist").read_bytes())
        if not isinstance(info, dict) or info.get("CFBundleVersion") != lock["d3dmetal"]:
            issues.append(f"D3DMetal must be {lock['d3dmetal']}")
    except (OSError, ValueError, plistlib.InvalidFileException):
        issues.append("D3DMetal version metadata is missing or invalid")
    return issues


def validate_runtime(state: Path, lock: dict) -> list[str]:
    return _issues({name: state / "runtime" / name for name in REQUIRED}, lock)


def _require(issues):
    if issues:
        raise ValueError("\n".join(issues))


def _relocate_dylibs(wine):
    """Remove the old checkout's absolute dependency paths from copied libraries."""
    libraries = sorted((wine / "lib").glob("*.dylib"))
    dependencies = {}
    names = {}
    for library in libraries:
        if not library.resolve().is_relative_to(wine.resolve()):
            raise ValueError(f"Wine library points outside the imported runtime: {library}")
        result = subprocess.run(["/usr/bin/otool", "-L", str(library)], check=True,
                                capture_output=True, text=True)
        links = [line.strip().split(" (", 1)[0] for line in result.stdout.splitlines()[1:]]
        if not links:
            raise ValueError(f"Cannot read library identity: {library}")
        dependencies[library] = links
        names[links[0]] = library.name
        names[library.name] = library.name
    # Plan all edits before changing any copied file. Unknown external links fail closed.
    edits = []
    for library, links in dependencies.items():
        args = ["-id", f"@rpath/{library.name}"] if links[0] != f"@rpath/{library.name}" else []
        for link in links[1:]:
            if link.startswith(("/System/", "/usr/lib/", "@")):
                continue
            name = names.get(link) or names.get(Path(link).name)
            if name is None:
                raise ValueError(f"Unbundled Wine dependency: {link}")
            args += ["-change", link, f"@loader_path/{name}"]
        if args:
            edits.append((library, args))
    for library, args in edits:
        subprocess.run(["/usr/bin/install_name_tool", *args, str(library)], check=True)
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(library)], check=True)


def import_runtime(state: Path, wine: Path, toolchain: Path, dxc: Path, lock: dict) -> None:
    state.mkdir(parents=True, exist_ok=True)
    # Concurrent MacBox imports share this lock; existing runtime data is never replaced.
    with (state / ".runtime-import.lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        destination = state / "runtime"
        if destination.exists() or destination.is_symlink():
            _require(validate_runtime(state, lock))
            return
        sources = {"wine": wine, "toolchain": toolchain, "dxc": dxc}
        _require(_issues(sources, lock))
        for source in sources.values():
            if state.resolve().is_relative_to(source.resolve()):
                raise ValueError(f"State must be outside the source runtime: {source}")
            for path in source.rglob("*"):
                if path.is_symlink() and (Path(os.readlink(path)).is_absolute() or
                                         not path.resolve().is_relative_to(source.resolve())):
                    raise ValueError(f"Runtime contains a non-portable symlink: {path}")
        with tempfile.TemporaryDirectory(prefix=".runtime-import-", dir=state) as temporary:
            staged = Path(temporary) / "runtime"
            for name, source in sources.items():
                shutil.copytree(source, staged / name, symlinks=True)
            _relocate_dylibs(staged / "wine")
            _require(_issues({name: staged / name for name in REQUIRED}, lock))
            if destination.exists() or destination.is_symlink():
                raise FileExistsError(f"Runtime appeared during import: {destination}")
            staged.rename(destination)


def environment(state: Path, engine: Path, lock: dict) -> dict:
    runtime = state / "runtime"
    compiler = runtime / "toolchain/bin/x86_64-w64-mingw32-clang"
    env = dict(os.environ)
    exact = {"CC", "CXX", "AR", "CFLAGS", "CXXFLAGS", "LDFLAGS", "RUSTFLAGS",
             "RUSTC", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER", "CARGO_BUILD_RUSTC",
             "CARGO_BUILD_RUSTC_WRAPPER", "CARGO_BUILD_RUSTC_WORKSPACE_WRAPPER",
             "CARGO_ENCODED_RUSTFLAGS", "CARGO_BUILD_RUSTFLAGS", "CARGO_BUILD_TARGET",
             "MACOSX_DEPLOYMENT_TARGET", "VICTORY_GAME_DIR", "VICTORY_CACHE_DIR",
             "VICTORY_DATA_DIR", "VICTORY_CONFIG"}
    prefixes = ("CC_", "CXX_", "AR_", "CFLAGS_", "CXXFLAGS_", "HOST_", "CARGO_TARGET_")
    for key in list(env):
        if key in exact or key.startswith(prefixes):
            env.pop(key)
    sdk = subprocess.run(["/usr/bin/xcrun", "--sdk", "macosx", "--show-sdk-path"],
                         check=True, capture_output=True, text=True).stdout.strip()
    if not sdk:
        raise ValueError("Xcode did not report a macOS SDK")
    env.update({
        "PATH": f"{Path.home() / '.cargo/bin'}:{runtime / 'toolchain/bin'}:{env.get('PATH', '')}",
        "SDKROOT": sdk, "HOST_CC": "/usr/bin/clang", "HOST_CXX": "/usr/bin/clang++",
        "RUSTUP_TOOLCHAIN": lock["rust"], "CARGO_TARGET_DIR": str(engine / "target"),
        "CARGO_TARGET_X86_64_PC_WINDOWS_GNULLVM_LINKER": str(compiler),
        "CC_x86_64_pc_windows_gnullvm": str(compiler),
        "AR_x86_64_pc_windows_gnullvm": str(runtime / "toolchain/bin/x86_64-w64-mingw32-ar"),
        "VICTORY_HELPER_DXC": str(engine / "target/dxc-d3dmetal"),
        "DXC_LIB": str(runtime / "wine" / METAL / "Resources/libdxcompiler.dylib"),
        "WINE": str(runtime / "wine/bin/wine"), "WINEPREFIX": str(state / "wineprefix"),
        "WINEDEBUG": "-all", "ROSETTA_ADVERTISE_AVX": "1",
        "WINEDLLOVERRIDES": "mscoree,mshtml=;winedbg.exe=d;d3d12,d3d12core,dxgi=b",
        "DYLD_FALLBACK_LIBRARY_PATH": f"{runtime / 'wine/lib'}:/usr/local/lib:/usr/lib",
    })
    return env


def stage_dlls(state: Path, engine: Path, lock: dict) -> None:
    _require(validate_runtime(state, lock))
    runtime = state / "runtime"
    sources = [runtime / "dxc/bin/x64" / name for name in ("dxcompiler.dll", "dxil.dll")]
    sources.append(runtime / "toolchain/x86_64-w64-mingw32/bin/libunwind.dll")
    target = engine / "target" / lock["target"]
    destinations = [target / profile / suffix for profile in ("debug", "release")
                    for suffix in ("", "deps")]
    destinations.append(engine / "target/fixtures" / lock["target"] / "debug")
    for destination in destinations:
        destination.mkdir(parents=True, exist_ok=True)
        for source in sources:
            shutil.copy2(source, destination / source.name)

# SPDX-License-Identifier: GPL-3.0-or-later
"""Test copying, failure recovery and environment isolation with local fixtures."""

import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="MacBox runtime ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.state = self.root / "state with spaces"
        self.engine = self.root / "engine with spaces"
        self.lock = {"wine_patch_sha256": "a" * 64, "d3dmetal": "4.0b3",
                     "target": "x86_64-pc-windows-gnullvm", "rust": "1.98.1"}
        self.sources = {name: self.root / name for name in runtime.REQUIRED}
        for name, files in runtime.REQUIRED.items():
            for relative in files:
                path = self.sources[name] / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(f"original {name}/{relative}".encode())
                path.chmod(0o755)
        (self.sources["wine"] / ".victory-patches").write_text(self.lock["wine_patch_sha256"])
        self.info = self.sources["wine"] / runtime.METAL / "Resources/Info.plist"
        self.info.write_bytes(plistlib.dumps({"CFBundleVersion": "4.0b3"}))

    def install(self):
        runtime.import_runtime(self.state, **self.sources, lock=self.lock)

    def test_import_preserves_sources_symlinks_and_existing_runtime(self):
        original = self.sources["wine"] / "bin/wine"
        (original.parent / "wine64").symlink_to("wine")
        self.install()
        copied = self.state / "runtime/wine/bin/wine"
        copied.write_text("local copy")
        self.assertTrue((copied.parent / "wine64").is_symlink())
        self.assertEqual(os.readlink(copied.parent / "wine64"), "wine")
        self.assertTrue(original.read_text().startswith("original"))
        self.install()
        self.assertEqual(copied.read_text(), "local copy")
        self.assertEqual(runtime.validate_runtime(self.state, self.lock), [])

    def test_missing_input_fails_before_creating_runtime(self):
        (self.sources["dxc"] / "bin/x64/dxil.dll").unlink()
        with self.assertRaisesRegex(ValueError, "dxil.dll"):
            self.install()
        self.assertFalse((self.state / "runtime").exists())

    def test_failed_relocation_removes_staging_and_keeps_source(self):
        with patch.object(runtime, "_relocate_dylibs", side_effect=ValueError("bad link")):
            with self.assertRaisesRegex(ValueError, "bad link"):
                self.install()
        self.assertFalse((self.state / "runtime").exists())
        self.assertEqual(list(self.state.glob(".runtime-import-*")), [])
        self.assertTrue((self.sources["wine"] / "bin/wine").read_text().startswith("original"))

    def test_rejects_external_symlinks_without_changing_target(self):
        outside = self.root / "outside"
        outside.write_text("preserve")
        (self.sources["wine"] / "lib/liboutside.dylib").symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "non-portable symlink"):
            self.install()
        self.assertEqual(outside.read_text(), "preserve")
        self.assertFalse((self.state / "runtime").exists())

    def test_rejects_state_inside_source(self):
        self.state = self.sources["wine"] / "nested-state"
        with self.assertRaisesRegex(ValueError, "outside the source"):
            self.install()

    def test_rejects_wrong_patch_and_metal_pins(self):
        self.install()
        wrong = {**self.lock, "wine_patch_sha256": "b" * 64, "d3dmetal": "3.0"}
        issues = runtime.validate_runtime(self.state, wrong)
        self.assertEqual(len(issues), 2)
        with self.assertRaisesRegex(ValueError, "patch stamp"):
            runtime.import_runtime(self.state, **self.sources, lock=wrong)
        self.assertEqual(runtime.validate_runtime(self.state, self.lock), [])

    def test_invalid_metal_metadata_is_an_issue(self):
        for contents in (b"not a plist", plistlib.dumps([])):
            with self.subTest(contents=contents):
                self.info.write_bytes(contents)
                with self.assertRaisesRegex(ValueError, "D3DMetal"):
                    self.install()

    def test_environment_preserves_user_settings_and_isolates_build(self):
        inherited = {"PATH": "/usr/bin", "RUSTFLAGS": "bad", "CC": "bad",
                     "CARGO_TARGET_DIR": "/old/Game/target", "WINE": "/old/wine",
                     "VICTORY_OUTPUT_SCALE": "0.25", "VICTORY_KEYS": "",
                     "VICTORY_GAME_DIR": "/old/game", "VICTORY_CACHE_DIR": "/old/cache"}
        compiler_overrides = ("RUSTC", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER",
                              "CARGO_BUILD_RUSTC", "CARGO_BUILD_RUSTC_WRAPPER",
                              "CARGO_BUILD_RUSTC_WORKSPACE_WRAPPER")
        inherited.update({key: "/other/compiler" for key in compiler_overrides})
        result = subprocess.CompletedProcess([], 0, stdout="/SDK with spaces\n")
        with patch.dict(os.environ, inherited, clear=True), patch.object(
                runtime.subprocess, "run", return_value=result):
            env = runtime.environment(self.state, self.engine, self.lock)
        self.assertEqual(env["VICTORY_KEYS"], "")
        self.assertEqual(env["VICTORY_OUTPUT_SCALE"], "0.25")
        for key in ("RUSTFLAGS", "CC", "VICTORY_GAME_DIR", "VICTORY_CACHE_DIR", *compiler_overrides):
            self.assertNotIn(key, env)
        self.assertEqual(env["SDKROOT"], "/SDK with spaces")
        self.assertEqual(env["RUSTUP_TOOLCHAIN"], "1.98.1")
        self.assertEqual(env["CARGO_TARGET_DIR"], str(self.engine / "target"))
        self.assertEqual(env["WINE"], str(self.state / "runtime/wine/bin/wine"))
        self.assertEqual(env["WINEPREFIX"], str(self.state / "wineprefix"))
        self.assertEqual(env["VICTORY_HELPER_DXC"], str(self.engine / "target/dxc-d3dmetal"))

    def test_dlls_are_available_to_launcher_and_test_executables(self):
        self.install()
        runtime.stage_dlls(self.state, self.engine, self.lock)
        output = self.engine / "target" / self.lock["target"]
        folders = [output / profile / suffix for profile in ("debug", "release")
                   for suffix in ("", "deps")]
        folders.append(self.engine / "target/fixtures" / self.lock["target"] / "debug")
        for folder in folders:
            for name in ("dxcompiler.dll", "dxil.dll", "libunwind.dll"):
                self.assertTrue((folder / name).read_bytes().startswith(b"original"))

    def test_relocation_maps_versioned_ids_and_signs_only_changed_copies(self):
        library = self.sources["wine"] / "lib/libhogweed.6.dylib"
        library.write_text("copy fixture")
        dependent = self.sources["wine"] / "lib/liba.dylib"
        dependent.write_text("dependent fixture")
        old = "/old/Game/deps/lib/libhogweed.6.9.dylib"
        output = f"{library}:\n\t{old} (compatibility version 1.0)\n\t/usr/lib/libSystem.B.dylib (compatibility version 1.0)\n"
        dependency_output = f"{dependent}:\n\t@rpath/liba.dylib (compatibility version 1)\n\t{old} (compatibility version 1)\n"
        results = [subprocess.CompletedProcess([], 0, stdout=value)
                   for value in (dependency_output, output, "", "", "", "")]
        with patch.object(runtime.subprocess, "run", side_effect=results) as run:
            runtime._relocate_dylibs(self.sources["wine"])
        commands = [call.args[0] for call in run.call_args_list]
        self.assertIn(["/usr/bin/install_name_tool", "-id", "@rpath/libhogweed.6.dylib", str(library)], commands)
        self.assertIn(["/usr/bin/codesign", "--force", "--sign", "-", str(library)], commands)
        self.assertIn(["/usr/bin/install_name_tool", "-change", old,
                       "@loader_path/libhogweed.6.dylib", str(dependent)], commands)

    def test_unknown_dependency_aborts_before_any_library_edit(self):
        library = self.sources["wine"] / "lib/liba.dylib"
        library.write_text("preserve")
        output = f"{library}:\n\t/old/liba.dylib (compatibility version 1)\n\t/unknown/libmissing.dylib (compatibility version 1)\n"
        with patch.object(runtime.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, stdout=output)) as run:
            with self.assertRaisesRegex(ValueError, "Unbundled"):
                runtime._relocate_dylibs(self.sources["wine"])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(library.read_text(), "preserve")


if __name__ == "__main__":
    unittest.main()

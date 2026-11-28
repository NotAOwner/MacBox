# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import signal
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import macbox


class MacBoxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="MacBox tests ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.state = self.root / "state"
        self.state.mkdir()
        self.game = self.root / "Game $() `not shell` é" / "game_scarlett_master.exe"
        self.game.parent.mkdir()
        self.game.write_bytes(b"synthetic fixture")

    def test_game_folder_and_executable_preserve_special_characters(self):
        self.assertEqual(macbox.game_path(self.game.parent), self.game)
        self.assertEqual(macbox.game_path(self.game), self.game)
        self.assertEqual(macbox.windows_path(self.game), "Z:" + str(self.game).replace("/", "\\"))

    def test_missing_game_fails(self):
        with self.assertRaisesRegex(RuntimeError, "not found"):
            macbox.game_path(self.root / "missing")

    def test_build_feature_selection_matches_upstream_launch(self):
        lock = {"target": "x86_64-pc-windows-gnullvm"}
        self.assertNotIn("--features", macbox.build_command(lock, {}))
        self.assertEqual(macbox.build_command(lock, {"VICTORY_DIAGNOSTICS": "1"})[-2:],
                         ["--features", "diagnostics"])

    def test_launch_reuses_current_helper_instead_of_relinking_engine(self):
        script = self.root / "tools/macos/dxc-d3dmetal.sh"
        script.parent.mkdir(parents=True)
        script.write_text("fixture")
        os.utime(script, (10, 10))
        helper = self.root / "helper"
        helper.write_text("fixture")
        helper.chmod(0o755)
        env = {"VICTORY_HELPER_DXC": str(helper)}
        with patch("macbox.subprocess.run") as run:
            macbox.prepare_helper(self.root, env)
            run.assert_not_called()
            helper.unlink()
            macbox.prepare_helper(self.root, env)
            run.assert_called_once()

    def test_config_replacement_and_read(self):
        macbox.write_config(self.state, {"game": str(self.game)})
        self.assertEqual(macbox.read_config(self.state)["game"], str(self.game))
        self.assertFalse((self.state / "config.json.tmp").exists())

    def test_state_copy_preserves_save_and_prefix_symlink(self):
        source = self.root / "old"
        for name in ("cache", "data", "wineprefix"):
            (source / name).mkdir(parents=True)
        (source / "data/save").write_bytes(b"save bytes")
        (source / "wineprefix/z:").symlink_to("/")
        with patch("macbox.subprocess.check_output", return_value="/usr/bin/Finder\n"):
            macbox.copy_state(source, self.state)
        self.assertEqual((self.state / "data/save").read_bytes(), b"save bytes")
        self.assertTrue((self.state / "wineprefix/z:").is_symlink())
        (self.state / "data/save").write_bytes(b"new save")
        self.assertEqual((source / "data/save").read_bytes(), b"save bytes")
        with self.assertRaisesRegex(RuntimeError, "refusing to replace"):
            macbox.copy_state(source, self.state)

    def test_state_import_refuses_running_wine(self):
        source = self.root / "old"
        for name in ("cache", "data", "wineprefix"):
            (source / name).mkdir(parents=True)
        with patch("macbox.subprocess.check_output", return_value="/some folder/bin/wine\n"):
            with self.assertRaisesRegex(RuntimeError, "Close Wine"):
                macbox.copy_state(source, self.state)
        self.assertFalse((self.state / "data").exists())

    def test_state_copy_failure_leaves_destination_unchanged(self):
        source = self.root / "old"
        for name in ("cache", "data", "wineprefix"):
            (source / name).mkdir(parents=True)
        with patch("macbox.subprocess.check_output", return_value=""), \
             patch("macbox.shutil.copytree", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                macbox.copy_state(source, self.state)
        self.assertEqual(list(self.state.iterdir()), [])

    def test_state_import_rejects_save_link_to_original_files(self):
        source = self.root / "old"
        for name in ("cache", "data", "wineprefix"):
            (source / name).mkdir(parents=True)
        (source / "data/save").symlink_to(self.game)
        with self.assertRaisesRegex(RuntimeError, "share files"):
            macbox.copy_state(source, self.state)
        self.assertFalse((self.state / "data").exists())

    def test_environment_keeps_overrides_but_uses_isolated_state(self):
        caller = {"VICTORY_OUTPUT": "1280x720", "VICTORY_KEYS": "", "VICTORY_CACHE_DIR": "old"}
        with patch("macbox.environment", return_value=caller):
            env = macbox.configured_environment(self.state, self.root, {}, {"game": str(self.game)})
        self.assertEqual(env["VICTORY_OUTPUT"], "1280x720")
        self.assertEqual(env["VICTORY_KEYS"], "")
        self.assertEqual(env["VICTORY_RENDER_SCALE"], "0.5")
        self.assertEqual(env["VICTORY_CACHE_DIR"], macbox.windows_path(self.state / "cache"))
        self.assertEqual(env["VICTORY_DATA_DIR"], macbox.windows_path(self.state / "data"))

    def test_subprocess_keeps_argv_environment_and_exit_status(self):
        script = self.root / "fake engine.py"
        script.write_text("import os,sys,json\nprint(json.dumps([sys.argv[1:],os.getcwd(),os.environ['VICTORY_KEYS']]))\nsys.exit(7)\n")
        env = dict(os.environ, VICTORY_KEYS="")
        command = [sys.executable, str(script), str(self.game), "a b", "$(touch nope)"]
        with contextlib.redirect_stdout(io.StringIO()):
            result = macbox.run_logged(command, self.root, env, self.state, "fixture", {"commit": "abc"})
        self.assertEqual(result, 7)
        log = next((self.state / "logs").glob("*.log"))
        captured = json.loads(log.read_text())
        self.assertEqual(captured, [command[2:], str(self.root), ""])
        self.assertEqual(json.loads(log.with_suffix(".json").read_text())["exit_code"], 7)
        self.assertFalse((self.root / "nope").exists())

    def test_doctor_does_not_build_or_create_state(self):
        missing = self.root / "not created"
        with patch("macbox.verify_engine", return_value=["engine missing"]), \
             patch("macbox.validate_runtime", return_value=[]), \
             patch("macbox.run_logged") as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(macbox.main(["--home", str(missing), "doctor"]), 1)
        run.assert_not_called()
        self.assertFalse(missing.exists())

    def test_completed_command_does_not_wait_for_inherited_output_pipe(self):
        script = self.root / "background.py"
        pid_file = self.root / "child.pid"
        script.write_text("import subprocess,sys,pathlib\n"
                          "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])\n"
                          "pathlib.Path(sys.argv[1]).write_text(str(child.pid))\n"
                          "print('command completed',flush=True)\n")
        started = time.monotonic()
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                result = macbox.run_logged([sys.executable, str(script), str(pid_file)], self.root,
                                           dict(os.environ), self.state, "child", {"commit": "abc"})
            self.assertEqual(result, 0)
            self.assertLess(time.monotonic() - started, 5)
            self.assertIn("command completed", next((self.state / "logs").glob("*.log")).read_text())
        finally:
            if pid_file.exists():
                os.kill(int(pid_file.read_text()), signal.SIGTERM)

    def test_dry_run_keeps_profile_and_does_not_launch(self):
        with patch("macbox.require_ready"), patch("macbox.platform.system", return_value="Darwin"), \
             patch("macbox.platform.machine", return_value="arm64"), \
             patch("macbox.environment", return_value={}), patch("macbox.run_logged") as run, \
             contextlib.redirect_stdout(io.StringIO()) as output:
            result = macbox.main(["--home", str(self.state), "run", "--dry-run", str(self.game)])
        self.assertEqual(result, 0)
        captured = json.loads(output.getvalue())
        self.assertEqual(captured["command"][-3:], [macbox.windows_path(self.game), "--console", "series-x"])
        self.assertEqual(captured["environment"]["VICTORY_KEYS"], "")
        run.assert_not_called()
        self.assertFalse((self.state / "logs").exists())

    def test_wine_tests_use_separate_state_and_the_supplied_pc_compiler(self):
        with patch("macbox.require_ready"), patch("macbox.prepare_helper"), patch("macbox.stage_dlls"), \
             patch("macbox.platform.system", return_value="Darwin"), \
             patch("macbox.platform.machine", return_value="arm64"), \
             patch("macbox.environment", return_value={}), patch("macbox.run_logged", return_value=0) as run:
            self.assertEqual(macbox.main(["--home", str(self.state), "test", "--wine"]), 0)
        env = run.call_args.args[2]
        self.assertEqual(env["WINEPREFIX"], str(self.state / "wineprefix-tests"))
        self.assertEqual(env["VICTORY_PC_DXC"], macbox.windows_path(self.state / "runtime/dxc/bin/x64/dxc.exe"))
        self.assertEqual(env["VICTORY_DATA_DIR"], macbox.windows_path(self.state / "test-data"))
        self.assertNotIn("VICTORY_GAME_DIR", env)

    def test_lock_blocks_simultaneous_mutation(self):
        with macbox.exclusive(self.state):
            with self.assertRaisesRegex(RuntimeError, "Another MacBox"):
                with macbox.exclusive(self.state):
                    self.fail("Second lock was acquired")

    def test_state_cannot_be_written_inside_checkout(self):
        with self.assertRaisesRegex(RuntimeError, "outside the repository"):
            macbox.main(["--home", str(macbox.ROOT / "private-state"), "doctor"])


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise pinning and preservation against a real, synthetic Git remote."""

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.engine import EngineError, engine_path, ensure_engine, read_lock, verify_engine


def git(directory, *args):
    return subprocess.check_output(
        ["git", "-c", "core.hooksPath=/dev/null", "-C", str(directory), *args],
        text=True, stderr=subprocess.PIPE,
    ).strip()


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.remote = self.root / "remote"
        self.remote.mkdir()
        git(self.remote, "init", "--quiet")
        git(self.remote, "config", "user.name", "Synthetic Test")
        git(self.remote, "config", "user.email", "test@example.invalid")
        git(self.remote, "config", "commit.gpgsign", "false")
        (self.remote / "Cargo.lock").write_text("version = 4\n", encoding="utf-8")
        self.play = "tools/macos/play-main-mac.sh"
        (self.remote / self.play).parent.mkdir(parents=True)
        (self.remote / self.play).write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        (self.remote / ".gitignore").write_text("/target/\n", encoding="utf-8")
        git(self.remote, "add", ".")
        git(self.remote, "commit", "--quiet", "-m", "Synthetic pin")
        self.lock = {
            "repository": str(self.remote), "commit": git(self.remote, "rev-parse", "HEAD"),
            "cargo_lock_sha256": self.digest("Cargo.lock"),
            "play_script_sha256": self.digest(self.play),
        }
        self.state = self.root / "state"

    def digest(self, relative):
        return hashlib.sha256((self.remote / relative).read_bytes()).hexdigest()

    def test_reads_lock_from_requested_root(self):
        (self.root / "engine.lock.json").write_text(json.dumps(self.lock), encoding="utf-8")
        self.assertEqual(read_lock(self.root), self.lock)
        self.assertEqual(engine_path(self.state, self.lock),
                         self.state / "sources" / ("halfwave-" + self.lock["commit"]))

    def test_rejects_missing_or_invalid_lock(self):
        with self.assertRaises(EngineError):
            read_lock(self.root)
        for content in ("{", "[]", json.dumps({**self.lock, "commit": "main"}),
                        json.dumps({**self.lock, "play_script_sha256": "bad"})):
            with self.subTest(content=content):
                (self.root / "engine.lock.json").write_text(content, encoding="utf-8")
                with self.assertRaises(EngineError):
                    read_lock(self.root)

    def test_fetches_pin_instead_of_newer_branch_tip(self):
        (self.remote / "newer.txt").write_text("new branch content", encoding="utf-8")
        git(self.remote, "add", ".")
        git(self.remote, "commit", "--quiet", "-m", "Newer than pin")
        installed = ensure_engine(self.state, self.lock)
        self.assertEqual(git(installed, "rev-parse", "HEAD"), self.lock["commit"])
        self.assertEqual(git(installed, "rev-parse", "--is-shallow-repository"), "true")
        self.assertEqual(git(installed, "rev-parse", "--abbrev-ref", "HEAD"), "HEAD")
        self.assertFalse((installed / "newer.txt").exists())
        self.assertEqual(verify_engine(installed, self.lock), [])
        self.assertEqual(ensure_engine(self.state, self.lock), installed)

    def test_rejects_tracked_staged_and_untracked_edits_without_erasing_them(self):
        for kind in ("tracked", "staged", "untracked"):
            with self.subTest(kind=kind):
                state = self.root / kind
                installed = ensure_engine(state, self.lock)
                changed = installed / ("Cargo.lock" if kind != "untracked" else "notes.txt")
                changed.write_text("preserve my change\n", encoding="utf-8")
                if kind == "staged":
                    git(installed, "add", "Cargo.lock")
                self.assertTrue(verify_engine(installed, self.lock))
                with self.assertRaises(EngineError):
                    ensure_engine(state, self.lock)
                self.assertEqual(changed.read_text(encoding="utf-8"), "preserve my change\n")

    def test_ignores_build_outputs(self):
        installed = ensure_engine(self.state, self.lock)
        (installed / "target").mkdir()
        (installed / "target" / "output").write_text("build result", encoding="utf-8")
        self.assertEqual(verify_engine(installed, self.lock), [])

    def test_rejects_wrong_head_and_preserves_existing_checkout(self):
        installed = ensure_engine(self.state, self.lock)
        other = {**self.lock, "commit": "0" * 40}
        wrong_destination = engine_path(self.state, other)
        installed.rename(wrong_destination)
        with self.assertRaisesRegex(EngineError, "engine HEAD"):
            ensure_engine(self.state, other)
        self.assertEqual(git(wrong_destination, "rev-parse", "HEAD"), self.lock["commit"])

    def test_failed_verification_leaves_no_installed_engine(self):
        for field in ("cargo_lock_sha256", "play_script_sha256"):
            with self.subTest(field=field):
                broken = {**self.lock, field: "0" * 64}
                with self.assertRaisesRegex(EngineError, "SHA-256"):
                    ensure_engine(self.state, broken)
                self.assertFalse(engine_path(self.state, broken).exists())
                self.assertEqual(list((self.state / "sources").iterdir()), [])

    def test_fetch_failure_leaves_no_installed_engine(self):
        unavailable = {**self.lock, "commit": "0" * 40}
        with self.assertRaises(EngineError):
            ensure_engine(self.state, unavailable)
        self.assertFalse(engine_path(self.state, unavailable).exists())
        self.assertEqual(list((self.state / "sources").iterdir()), [])

    def test_checkout_does_not_run_template_hooks(self):
        template = self.root / "template"
        hooks = template / "hooks"
        hooks.mkdir(parents=True)
        hook = hooks / "post-checkout"
        hook.write_text("#!/bin/sh\nprintf invoked > hook-ran\n", encoding="utf-8")
        hook.chmod(0o755)
        with patch.dict("os.environ", {"GIT_TEMPLATE_DIR": str(template)}):
            installed = ensure_engine(self.state, self.lock)
        self.assertFalse((installed / "hook-ran").exists())
        self.assertTrue((installed / ".git/hooks/post-checkout").exists())


if __name__ == "__main__":
    unittest.main()

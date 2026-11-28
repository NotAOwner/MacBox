# SPDX-License-Identifier: GPL-3.0-or-later
"""Fetch and verify MacBox's externally pinned Halfwave source checkout."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


class EngineError(RuntimeError):
    """The pinned engine cannot be acquired or verified."""


def _validate_lock(lock: dict) -> None:
    if not isinstance(lock, dict):
        raise EngineError("engine.lock.json must contain an object")
    if not isinstance(lock.get("repository"), str) or not lock["repository"].strip():
        raise EngineError("engine lock requires a repository")
    for key, size in (("commit", 40), ("cargo_lock_sha256", 64),
                      ("play_script_sha256", 64)):
        if not isinstance(lock.get(key), str) or not re.fullmatch(
            rf"[0-9a-f]{{{size}}}", lock[key]
        ):
            raise EngineError(f"engine lock requires a lowercase {size}-hex {key}")


def read_lock(root: Path) -> dict:
    """Read the repository's lock; reject incomplete or ambiguous revisions."""
    try:
        lock = json.loads((root / "engine.lock.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EngineError(f"cannot read engine.lock.json: {exc}") from exc
    _validate_lock(lock)
    return lock


def engine_path(state: Path, lock: dict) -> Path:
    _validate_lock(lock)
    return state / "sources" / f"halfwave-{lock['commit']}"


def _git(directory: Path, *args: str) -> str:
    command = ["git", "--no-optional-locks", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
               "-c", "submodule.recurse=false", "-c", "fetch.recurseSubmodules=false",
               "-C", str(directory), *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        raise EngineError(f"git {args[0]} failed: {detail}") from exc
    return result.stdout.strip()


def verify_engine(engine: Path, lock: dict) -> list[str]:
    """Return problems without modifying an existing checkout or its files."""
    _validate_lock(lock)
    problems = []
    if engine.is_symlink() or not engine.is_dir():
        return [f"engine is not a regular checkout directory: {engine}"]
    try:
        top = Path(_git(engine, "rev-parse", "--show-toplevel"))
        if top.resolve() != engine.resolve():
            return [f"engine directory is not the Git checkout root: {engine}"]
        head = _git(engine, "rev-parse", "HEAD")
        if head != lock["commit"]:
            problems.append(f"engine HEAD is {head}; expected {lock['commit']}")
        status = _git(engine, "status", "--porcelain=v1", "-z", "--untracked-files=all")
        if status:
            problems.append("engine has tracked or untracked changes: " + status.replace("\0", "; "))
    except EngineError as exc:
        problems.append(str(exc))
    for relative, key in (("Cargo.lock", "cargo_lock_sha256"),
                          ("tools/macos/play-main-mac.sh", "play_script_sha256")):
        try:
            actual = hashlib.sha256((engine / relative).read_bytes()).hexdigest()
            if actual != lock[key]:
                problems.append(f"{relative} SHA-256 is {actual}; expected {lock[key]}")
        except OSError as exc:
            problems.append(f"cannot read {relative}: {exc}")
    return problems


def _require_verified(engine: Path, lock: dict) -> Path:
    problems = verify_engine(engine, lock)
    if problems:
        raise EngineError("engine verification failed:\n" + "\n".join(problems))
    return engine


def ensure_engine(state: Path, lock: dict) -> Path:
    """Install a verified pin atomically; callers serialize state mutations."""
    destination = engine_path(state, lock)
    if os.path.lexists(destination):
        return _require_verified(destination, lock)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".halfwave-fetch-", dir=destination.parent) as scratch:
        checkout = Path(scratch) / "checkout"
        checkout.mkdir()
        _git(checkout, "init", "--quiet")
        _git(checkout, "remote", "add", "--", "origin", lock["repository"])
        _git(checkout, "fetch", "--quiet", "--depth=1", "--no-tags",
             "--no-recurse-submodules", "origin", lock["commit"])
        _git(checkout, "checkout", "--quiet", "--detach", "--no-recurse-submodules", "FETCH_HEAD")
        _require_verified(checkout, lock)
        if os.path.lexists(destination):
            return _require_verified(destination, lock)
        checkout.rename(destination)
    return destination

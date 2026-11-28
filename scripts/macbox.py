#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""MacBox's local setup and launch adapter for the pinned, unmodified Halfwave."""
import argparse
import codecs
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import platform
import shutil
import selectors
import signal
import subprocess
import sys
import tempfile

from engine import engine_path, ensure_engine, read_lock, verify_engine
from runtime import environment, import_runtime, stage_dlls, validate_runtime

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HOME = Path.home() / "Library/Application Support/MacBox"


def read_config(state):
    file = state / "config.json"
    return json.loads(file.read_text()) if file.exists() else {}


def write_config(state, config):
    path = state / "config.json.tmp"
    path.write_text(json.dumps(config, indent=2) + "\n")
    path.replace(state / "config.json")


@contextmanager
def exclusive(state):
    state.mkdir(parents=True, exist_ok=True)
    with (state / ".lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Another MacBox operation is using this state folder.")
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def game_path(value):
    path = Path(value).expanduser().resolve()
    if path.is_dir():
        path /= "game_scarlett_master.exe"
    if not path.is_file():
        raise RuntimeError(f"Game executable not found: {path}")
    return path


def windows_path(path):
    return "Z:" + str(path.resolve()).replace("/", "\\")


def copy_state(source, state):
    """Make an isolated copy of a stopped session, never merge/replace saves."""
    source = source.expanduser().resolve()
    if source == state or source in state.parents or state in source.parents:
        raise RuntimeError("Source and destination state folders must be separate.")
    names = ("cache", "data", "wineprefix")
    if any((state / name).exists() for name in names):
        raise RuntimeError("State already exists; refusing to replace cache, saves or Wine prefix.")
    if not all((source / name).is_dir() for name in names):
        raise RuntimeError("State source must contain cache, data and wineprefix folders.")
    for name in ("cache", "data"):
        folder = source / name
        for path in folder.rglob("*"):
            if path.is_symlink() and (Path(os.readlink(path)).is_absolute()
                                      or not path.resolve().is_relative_to(folder.resolve())):
                raise RuntimeError(f"State symlink would share files with another installation: {path}")
    processes = subprocess.check_output(["ps", "-axo", "comm="], text=True)
    if any(Path(line.strip()).name in ("victory.exe", "wine", "wine64", "wineserver")
           for line in processes.splitlines()):
        raise RuntimeError("Close Wine/game sessions before copying their state.")
    with tempfile.TemporaryDirectory(prefix=".state-import-", dir=state) as tmp:
        for name in names:
            shutil.copytree(source / name, Path(tmp) / name, symlinks=True)
        for name in names:
            (Path(tmp) / name).rename(state / name)


def configured_environment(state, engine, lock, config, game=None):
    env = environment(state, engine, lock)
    for key, value in {"VICTORY_OUTPUT": "1920x1080", "VICTORY_RENDER_SCALE": "0.5",
                       "VICTORY_LOG": "info", "VICTORY_KEYS": ""}.items():
        env.setdefault(key, value)
    env["VICTORY_CACHE_DIR"] = windows_path(state / "cache")
    env["VICTORY_DATA_DIR"] = windows_path(state / "data")
    selected = game or config.get("game")
    if selected:
        env["VICTORY_GAME_DIR"] = windows_path(game_path(selected).parent)
    return env


def require_ready(state, engine, lock):
    issues = verify_engine(engine, lock) + validate_runtime(state, lock)
    if issues:
        raise RuntimeError("\n".join(issues))


def prepare_helper(engine, env):
    (engine / "target").mkdir(exist_ok=True)
    helper = Path(env["VICTORY_HELPER_DXC"])
    source = engine / "tools/macos/dxc-d3dmetal.sh"
    if not os.access(helper, os.X_OK) or source.stat().st_mtime > helper.stat().st_mtime:
        subprocess.run(["sh", "tools/macos/dxc-d3dmetal.sh", str(helper)],
                       cwd=engine, env=env, check=True)


def build_command(lock, env):
    args = ["cargo", "build", "--locked", "--release", "-p", "victory", "--target", lock["target"]]
    if env.get("VICTORY_DIAGNOSTICS") == "1":
        args += ["--features", "diagnostics"]
    return args


def run_logged(argv, engine, env, state, label, lock):
    logs = state / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"-{os.getpid()}-{label}"
    # Local-only evidence: includes user's paths, never uploaded by MacBox or CI.
    report = {"engine": lock["commit"], "command": argv, "cwd": str(engine),
              "environment": {k: v for k, v in env.items()
                              if k.startswith("VICTORY_") or k in
                              ("WINE", "WINEPREFIX", "DXC_LIB", "RUSTUP_TOOLCHAIN")}}
    (logs / (name + ".json")).write_text(json.dumps(report, indent=2) + "\n")
    path = logs / (name + ".log")
    print(f"Log: {path}", flush=True)
    with path.open("w") as output:
        process = subprocess.Popen(argv, cwd=engine, env=env, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT,
                                   start_new_session=True)
        try:
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    events = selector.select(timeout=0.1)
                    if events:
                        chunk = os.read(process.stdout.fileno(), 65536)
                        if not chunk:
                            break
                        text = decoder.decode(chunk)
                        output.write(text)
                        output.flush()
                        print(text, end="", flush=True)
                    elif process.poll() is not None:
                        # Wine services can inherit stdout and outlive the CLI.
                        break
            text = decoder.decode(b"", final=True)
            output.write(text)
            print(text, end="", flush=True)
            result = process.wait()
        except KeyboardInterrupt:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            result = 130
        finally:
            process.stdout.close()
    report["exit_code"] = result
    (logs / (name + ".json")).write_text(json.dumps(report, indent=2) + "\n")
    return result


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--home", type=Path, default=Path(os.environ.get("MACBOX_HOME", DEFAULT_HOME)))
    cli.add_argument("--version", action="version", version="MacBox Halfwave 0.1")
    sub = cli.add_subparsers(dest="command", required=True)
    setup = sub.add_parser("setup", help="Fetch pinned source and import a compatible local runtime")
    for name in ("wine", "toolchain", "dxc", "game", "state-from"):
        setup.add_argument("--" + name, type=Path)
    sub.add_parser("doctor", help="Check installation without building or launching")
    sub.add_parser("build", help="Build the pinned Windows release with D3DMetal's helper")
    run = sub.add_parser("run", help="Launch with the same Halfwave profile")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("game", nargs="?", type=Path)
    run.add_argument("args", nargs=argparse.REMAINDER)
    engine = sub.add_parser("engine", help="Pass arguments after -- to upstream victory.sh")
    engine.add_argument("args", nargs=argparse.REMAINDER)
    test = sub.add_parser("test", help="Test MacBox's wrapper; optionally run the engine's suites")
    kind = test.add_mutually_exclusive_group()
    kind.add_argument("--engine", action="store_true", help="Native Halfwave Rust workspace tests")
    kind.add_argument("--wine", action="store_true", help="Halfwave Windows/GPU suite under Wine")
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    state = args.home.expanduser().resolve()
    if state == ROOT or ROOT in state.parents:
        raise RuntimeError("Keep MacBox state outside the repository.")
    if args.command == "test" and not (args.engine or args.wine):
        return subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=ROOT)
    lock = read_lock(ROOT)
    engine = engine_path(state, lock)
    config = read_config(state)
    if args.command == "doctor":
        issues = verify_engine(engine, lock) + validate_runtime(state, lock)
        if config.get("game"):
            try:
                game_path(config["game"])
            except RuntimeError as error:
                issues.append(str(error))
        else:
            issues.append("No game configured: use setup --game /path/to/game")
        print(f"Engine: {lock['commit']}\nState: {state}")
        print("\n".join(issues) if issues else "Ready: source and runtime checks passed (no game launched).")
        return int(bool(issues))
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise RuntimeError("Game setup/build/run require Apple Silicon macOS.")
    if args.command == "run" and args.dry_run:
        require_ready(state, engine, lock)
        value = args.game or config.get("game")
        if not value:
            raise RuntimeError("Configure a game with setup --game first.")
        env = configured_environment(state, engine, lock, config, value)
        command = [str(engine / "tools/macos/play-main-mac.sh"), windows_path(game_path(value)),
                   "--console", "series-x", *strip_separator(args.args)]
        print(json.dumps({"command": command, "environment": {k:v for k,v in env.items()
              if k.startswith("VICTORY_") or k in ("WINE", "WINEPREFIX")}}, indent=2))
        return 0
    with exclusive(state):
        if args.command == "setup":
            if args.game:
                config["game"] = str(game_path(args.game))
            supplied = (args.wine, args.toolchain, args.dxc)
            if any(supplied) and not all(supplied):
                raise RuntimeError("Supply --wine, --toolchain and --dxc together.")
            engine = ensure_engine(state, lock)
            if all(supplied):
                import_runtime(state, *[p.expanduser().resolve() for p in supplied], lock)
            require_ready(state, engine, lock)
            if args.state_from:
                copy_state(args.state_from, state)
            for name in ("cache", "data", "logs"):
                (state / name).mkdir(exist_ok=True)
            write_config(state, config)
            print(f"Setup complete. State: {state}\nNext: ./macbox build")
            return 0
        require_ready(state, engine, lock)
        env = configured_environment(state, engine, lock, config, getattr(args, "game", None))
        if args.command == "build":
            prepare_helper(engine, env)
            command = build_command(lock, env)
            result = run_logged(command, engine, env, state, "build", lock)
            if not result:
                stage_dlls(state, engine, lock)
            return result
        if args.command == "test":
            prepare_helper(engine, env)
            env.pop("VICTORY_GAME_DIR", None)
            env["VICTORY_CACHE_DIR"] = windows_path(state / "test-cache")
            env["VICTORY_DATA_DIR"] = windows_path(state / "test-data")
            if args.wine:
                env["WINEPREFIX"] = str(state / "wineprefix-tests")
                env.setdefault("VICTORY_PC_DXC", windows_path(state / "runtime/dxc/bin/x64/dxc.exe"))
                stage_dlls(state, engine, lock)
                command = [str(engine / "tools/macos/test-wine.sh"), "--locked", "--workspace",
                           "--no-fail-fast", "--", "--show-output"]
            else:
                command = ["cargo", "test", "--locked", "--workspace", "--no-fail-fast", "--", "--show-output"]
            return run_logged(command, engine, env, state, "tests", lock)
        prepare_helper(engine, env)
        stage_dlls(state, engine, lock)
        if args.command == "engine":
            command = [str(engine / "tools/macos/victory.sh"), *strip_separator(args.args)]
        else:
            value = args.game or config.get("game")
            if not value:
                raise RuntimeError("Configure a game with setup --game first.")
            command = [str(engine / "tools/macos/play-main-mac.sh"), windows_path(game_path(value)),
                       "--console", "series-x", *strip_separator(args.args)]
        return run_logged(command, engine, env, state, args.command, lock)


def strip_separator(args):
    return args[1:] if args[:1] == ["--"] else args


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as error:
        print(f"MacBox: {error}", file=sys.stderr)
        sys.exit(1)

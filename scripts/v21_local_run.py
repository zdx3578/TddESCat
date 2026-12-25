"""Check native dependencies, run Public25, replay all actions and audit the public logs."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import mkdtemp
import tomllib
import traceback


ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "config/v21_local_run.toml"
BENCH = ROOT / "tests/bench"


def check_bundle(bundle):
    games = tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]
    profile = tomllib.loads((ROOT / "config/v21_diagnostic.toml").read_text())
    pin = json.loads((ROOT / "config/official-public25-sources.json").read_bytes())
    if len(games) != 25 or set(games) != set(pin["games"]) or profile["ordinary_actions"] != 300:
        raise ValueError("Expected the pinned Public25 suite with 300 ordinary actions per game")
    files = {bundle / "offline_public_games_manifest.json": pin["catalog_sha256"]}
    for game in games:
        name, revision = game.split("-")
        folder = bundle / "environment_files" / name / revision
        files[folder / (name + ".py")] = pin["games"][game]["source_sha256"]
        files[folder / "metadata.json"] = pin["games"][game]["metadata_sha256"]
    for path, expected in files.items():
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Public25 file hash differs: {path}")
    return {key: pin[key] for key in ("source_repository", "source_revision", "source_path", "catalog_sha256")}


def check(config):
    settings = tomllib.loads(config.read_text(encoding="utf-8"))

    def resolve(value):
        return (config.parent / value).resolve()

    bundle, julia, gap = (resolve(settings[key]) for key in ("bundle", "julia", "gap"))
    roots = settings["gap_roots"]
    if not isinstance(roots, list) or not roots:
        raise ValueError("gap_roots must be a nonempty list of directories")
    roots = [resolve(value) for value in roots]
    for root in roots:
        if ";" in str(root) or not root.is_dir():
            raise ValueError(f"Invalid GAP root: {root}")
    search = ";".join(map(str, roots))
    source = check_bundle(bundle)
    versions = {name: version(name) for name in ("arc-agi", "arcengine", "numpy")}
    versions["julia"] = subprocess.check_output(
        [julia, "--startup-file=no", "-e", 'include("julia/TddESCat/src/AdjacentEffects.jl"); print(VERSION)'],
        cwd=ROOT, text=True)
    # Exercise the actual equalizer protocol before starting an official session.
    reply = subprocess.check_output(
        [gap, "-l", search, "-b", "-q", "-r", "-A", "--quitonbreak", "--alwaystrace",
         BENCH / "v21_cap_fibers.g"], cwd=ROOT, text=True, input="-2 3\n4 8 10\n4 5 10\n0\n").splitlines()
    if reply[1:] != ["same 1 3", "finished"] or not reply[0].startswith("ready "):
        raise RuntimeError(f"Native CAP probe failed: {reply}")
    versions.update(zip(("gap", "CAP", "FinSetsForCAP"), reply[0].split()[1:], strict=True))
    if versions != settings["versions"]:
        raise ValueError(f"Installed versions {versions} differ from {config}: {settings['versions']}")
    info = dict(python=platform.python_version(), versions=versions, source=source,
                wrapper_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                config_sha256=sha256(config.read_bytes()).hexdigest())
    command = ["v21_action_timing.py", "--bundle", str(bundle), "--julia", str(julia),
               "--gap", str(gap), "--gap-root", search]
    return info, command, resolve(settings["output_parent"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT)
    parser.add_argument("--check", action="store_true", help="Verify installation without starting a game")
    options = parser.parse_args()
    info, command, parent = check(options.config.resolve())
    sys.path.insert(0, str(BENCH))
    import v21_action_timing as timing
    from v21_progress_audit import audit

    print(json.dumps(info, indent=2), flush=True)
    if options.check:
        return
    parent.mkdir(parents=True, exist_ok=True)
    prefix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-")
    directory = Path(mkdtemp(prefix=prefix, dir=parent))
    capture = directory / "capture"
    print(f"Public25 live run, fixed replay and audit: {directory}", flush=True)
    timing.live.save(directory / "preflight.json", info)
    original = sys.argv
    with (directory / "run.log").open("x", encoding="utf-8", buffering=1) as log:
        try:
            # Both existing command-line parsers consume the same arguments.
            sys.argv = [*command, "--output", str(capture)]
            with redirect_stdout(log), redirect_stderr(log):
                timing.main()
                report = audit(capture)
                timing.live.save(capture / "audit.json", report)
        except BaseException:
            traceback.print_exc(file=log)
            raise
        finally:
            sys.argv = original
    print(json.dumps(report["totals"], indent=2))


if __name__ == "__main__":
    main()

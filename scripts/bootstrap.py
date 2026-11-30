"""Install locked packages into explicitly configured native host interpreters."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory, NamedTemporaryFile

if sys.version_info < (3, 11):
    raise SystemExit("Invoke bootstrap with the configured native Python 3.12.9")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/src"))

from tddesc_tools.toolchain import check_launcher, host_executable, julia_depot_path, load_runtime


def install_python(uv, python, project, extras):
    # PEP 751 retains the locked wheel URLs and hashes, including the CPU Torch index.
    env = {name: value for name, value in os.environ.items()
           if not name.startswith(("UV_", "PIP_", "PYTHON", "CONDA_")) and name != "VIRTUAL_ENV"}
    with TemporaryDirectory() as directory:
        # A checkout may retain a historical virtual environment. Resolve the
        # two exact metadata files in a clean directory with the supplied host.
        source = Path(directory) / "locked-project"
        source.mkdir()
        for name in ("pyproject.toml", "uv.lock"):
            shutil.copyfile(project / name, source / name)
        lock = Path(directory) / "pylock.toml"
        export = [uv, "export", "--project", source, "--python", python, "--no-python-downloads",
                  "--locked", "--no-build", "--no-build-isolation", "--no-emit-project",
                  "--group", "build", "--format", "pylock.toml", "--output-file", lock]
        for extra in extras:
            export.extend(["--extra", extra])
        subprocess.run(export, cwd=source, env=env, stdout=subprocess.DEVNULL, check=True)
        install = [uv, "pip", "install", "--python", python, "--no-python-downloads",
                   "--no-break-system-packages", "--no-build-isolation"]
        subprocess.run([*install, "--require-hashes", "--only-binary", ":all:", "-r", lock],
                       cwd=ROOT, env=env, check=True)
        # Both lockfiles include the exact local-package build backend.
        subprocess.run([*install, "--no-deps", "--editable", project], cwd=ROOT, env=env, check=True)
    subprocess.run([uv, "pip", "check", "--python", python, "--no-python-downloads"],
                   cwd=ROOT, env=env, check=True)


def main():
    check_launcher()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config/runtime.local.toml",
                        help="Host executable and account configuration")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--compute-only", action="store_true", help="Install only the locked computation packages")
    group.add_argument("--v13", action="store_true", help="Build the complete native toolchain")
    args = parser.parse_args()
    config = args.config.resolve()
    runtime = load_runtime(ROOT, config, require_depot=False, python_only=args.compute_only)
    uv = host_executable(runtime["uv"]["executable"])
    version = subprocess.check_output([uv, "--version"], text=True).split()
    if len(version) < 2 or version[0] != "uv" or ("version" in runtime["uv"] and runtime["uv"]["version"] != version[1]):
        raise ValueError(f"Unexpected installer at {uv}: {' '.join(version)}")
    python = runtime["python"]["executable"]
    compute = runtime["compute_python"]["executable"]
    if not args.compute_only:
        install_python(uv, python, ROOT / "python", ())
        subprocess.run([python, "-I", "-c", "import arc_agi, arcengine, tddesc_env, tddesc_tools"],
                       cwd=ROOT, check=True)
    install_python(uv, compute, ROOT / "python/compute", ("circuit", "history"))
    subprocess.run([compute, "-I", "-c", "import aalpy, cirkit, cvc5, numpy, torch, tddesc_compute.worker"],
                   cwd=ROOT, check=True)
    if args.compute_only:
        return
    subprocess.run([python, "-I", ROOT / "scripts/check_sources.py", "--config", ROOT / "config/sources.lock.toml"],
                   cwd=ROOT, check=True)
    rust_env = {**os.environ, "RUSTC": runtime["rustc"]["executable"], "RUSTUP_AUTO_INSTALL":"0"}
    cargo = runtime["cargo"]["executable"]
    subprocess.run([cargo, "build", "--release", "--locked", "-p", "tddesc-stitch", "-p", "tddesc-factor-kernel"],
                   cwd=ROOT, env=rust_env, check=True)
    depot = Path(runtime["julia_cache"]["depot"])
    depot.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "JULIA_LOAD_PATH":"@:@stdlib",
           "JULIA_DEPOT_PATH":julia_depot_path(runtime)}
    julia = [runtime["julia"]["executable"], "--startup-file=no", f"--project={ROOT / 'julia/TddESCat'}"]
    subprocess.run([*julia, "-e", "using Pkg; Pkg.instantiate(; update_registry=false)"], cwd=ROOT, env=env, check=True)
    subprocess.run([*julia, ROOT / "scripts/preflight_julia.jl", "--config", config], cwd=ROOT, env=env, check=True)
    subprocess.run([python, "-I", ROOT / "scripts/check_toolchain.py", "--config", config], cwd=ROOT, check=True)
    destination = ROOT / "config/runtime.local.toml"
    if destination.resolve() != config:
        # Preserve deployment accounts, private directories and local path choices.
        with NamedTemporaryFile(dir=destination.parent, delete=False) as f:
            staged = Path(f.name)
            try:
                f.write(config.read_bytes())
                f.flush()
                os.fsync(f.fileno())
                os.replace(staged, destination)
            finally:
                staged.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError) as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)

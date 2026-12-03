"""Install locked packages into explicitly configured native host interpreters."""

import argparse
import fcntl
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

if sys.version_info < (3, 11):
    raise SystemExit("Invoke bootstrap with the configured native Python 3.12.9")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python/src"))

from tddesc_tools.native_build import build_native_workers
from tddesc_tools.toolchain import check_launcher, host_executable, julia_depot_path, load_runtime, runtime_config, runtime_home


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
    subprocess.run([uv, "pip", "check", "--python", python, "--no-python-downloads"],
                   cwd=ROOT, env=env, check=True)


def check_python_source(python, source, imports):
    code = "import sys; sys.path.insert(0,sys.argv[1]); " + imports
    subprocess.run([python, "-I", "-B", "-c", code, str(source)], cwd=ROOT, check=True)


def main():
    check_launcher()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path,
                        help="Host executable and account configuration")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--compute-only", action="store_true", help="Install only the locked computation packages")
    group.add_argument("--v13", action="store_true", help="Build the complete native toolchain")
    args = parser.parse_args()
    config = runtime_config(ROOT, args.config)
    runtime = load_runtime(ROOT, config, require_depot=False, python_only=args.compute_only)
    uv = host_executable(runtime["uv"]["executable"])
    version = subprocess.check_output([uv, "--version"], text=True).split()
    if len(version) < 2 or version[0] != "uv" or ("version" in runtime["uv"] and runtime["uv"]["version"] != version[1]):
        raise ValueError(f"Unexpected installer at {uv}: {' '.join(version)}")
    python = runtime["python"]["executable"]
    compute = runtime["compute_python"]["executable"]
    shared = runtime_home(ROOT)
    shared.mkdir(parents=True, exist_ok=True)
    with (shared / "python-install.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not args.compute_only:
            install_python(uv, python, ROOT / "python", ())
            check_python_source(python, ROOT / "python/src", "import arc_agi, arcengine, tddesc_env, tddesc_tools")
        install_python(uv, compute, ROOT / "python/compute", ("circuit", "history"))
        check_python_source(compute, ROOT / "python/compute/src",
                            "import aalpy, cirkit, cvc5, numpy, torch, tddesc_compute.worker")
    if args.compute_only:
        return
    subprocess.run([python, "-I", ROOT / "scripts/check_sources.py", "--config", ROOT / "config/sources.lock.toml"],
                   cwd=ROOT, check=True)
    build_native_workers(ROOT, runtime)
    depot = Path(runtime["julia_cache"]["depot"])
    depot.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "JULIA_LOAD_PATH":"@:@stdlib",
           "JULIA_DEPOT_PATH":julia_depot_path(runtime)}
    julia = [runtime["julia"]["executable"], "--startup-file=no", f"--project={ROOT / 'julia/TddESCat'}"]
    subprocess.run([*julia, "-e", "using Pkg; Pkg.instantiate(; update_registry=false)"], cwd=ROOT, env=env, check=True)
    subprocess.run([*julia, ROOT / "scripts/preflight_julia.jl", "--config", config], cwd=ROOT, env=env, check=True)
    subprocess.run([python, "-I", ROOT / "scripts/check_toolchain.py", "--config", config], cwd=ROOT, check=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError) as error:
        sys.exit(str(error))
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)

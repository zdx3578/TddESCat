"""Read the native deployment toolchain without package dependencies or discovery."""

import json
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tomllib

REPOSITORY = Path(__file__).resolve().parents[3]
COMPUTE_PYTHON = "@compute_python"
PYTHON_IDENTITY = (
    "import json, sys, sysconfig; "
    "print(json.dumps([sys.executable, sys.prefix, sys.base_prefix, "
    "'.'.join(map(str,sys.version_info[:3])),sysconfig.get_path('purelib')]))"
)


def primary_checkout(root):
    root = Path(root).resolve()
    if not (root / ".git").exists():
        return root
    git = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                         capture_output=True, text=True)
    return Path(git.stdout.strip()).resolve().parent if git.returncode == 0 else root


def runtime_home(root=REPOSITORY):
    return primary_checkout(root).parent / ".runtime/TddESCat"


def runtime_config(root=REPOSITORY, path=None):
    if path is not None:
        return Path(path).resolve()
    root = Path(root).resolve()
    local = root / "config/runtime.local.toml"
    if not (root / ".git").exists() and local.is_file():
        return local
    shared = runtime_home(root) / "runtime.local.toml"
    return shared if shared.exists() or not local.exists() else local


def runtime_identity(root, runtime, path=None):
    """Check the loaded configuration against its on-disk source without copying credentials."""
    selected = runtime_config(root, path).resolve(strict=True)
    data = selected.read_bytes()
    if tomllib.loads(data.decode("utf-8")) != runtime:
        raise ValueError("Native runtime configuration changed after loading")
    return {"path": str(selected), "sha256": sha256(data).hexdigest()}


def run_output_root(root, config=None, setting=None):
    if setting is not None:
        setting = Path(setting)
        configured = (config.parent / setting).resolve()
        # Existing built-in profiles name the checkout's runs directory.
        if setting.is_absolute() or configured != (Path(root) / "runs").resolve():
            return configured
    return runtime_home(root) / "runs"


def host_executable(value):
    path = Path(value)
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        raise ValueError(f"An absolute executable on the host is required: {path}")
    return path


def native_python_path(value):
    path = host_executable(value)
    # Check before resolving: a virtual environment usually links its python
    # directly to the base interpreter and resolution would erase that fact.
    candidate = path
    visited = set()
    while True:
        if candidate in visited:
            raise ValueError(f"Cyclic Python executable link: {path}")
        visited.add(candidate)
        physical_parent = candidate.parent.resolve()
        for parent in (*candidate.parents, physical_parent, *physical_parent.parents):
            if (parent.name in (".venv", "venv") or (parent / "pyvenv.cfg").is_file()
                    or (parent / "conda-meta/history").is_file()):
                raise ValueError(f"A native Python installation is required: {path}")
        if not candidate.is_symlink():
            return path
        candidate = candidate.parent / candidate.readlink()


def check_launcher():
    native_python_path(sys.executable)
    if sys.prefix != sys.base_prefix:
        raise ValueError("Run this command with the configured native Python")


def native_python(value, version):
    path = native_python_path(value)
    output = subprocess.check_output([path, "-I", "-c", PYTHON_IDENTITY], text=True)
    exe, prefix, base, actual, packages = json.loads(output)
    if (prefix != base or actual != version or not path.samefile(exe)
            or not Path(packages).is_absolute()):
        raise ValueError(f"Expected native Python {version} at {path}, found {actual} in {prefix}")
    return path, Path(packages).resolve()


def configured_host_python(root=REPOSITORY, role="compute_python", value=None):
    root = Path(root)
    config = runtime_config(root)
    runtime = tomllib.loads(config.read_text())
    lock = tomllib.loads((root / "config/toolchains.toml").read_text())
    if role not in runtime:
        raise ValueError(f"Configure the native [{role}] interpreter in {config}")
    spec = runtime[role]
    if spec["version"] != lock["python"]["version"]:
        raise ValueError(f"Native Python version differs from config/toolchains.toml: {role}")
    configured = native_python_path(spec["executable"])
    if value is not None and value != COMPUTE_PYTHON:
        supplied = native_python_path(value)
        if not configured.samefile(supplied):
            raise ValueError(f"Compute executable differs from the configured native Python: {supplied}")
    python, _ = native_python(configured, spec["version"])
    return python


def load_runtime(root, path=None, *, require_depot=True, python_only=False):
    check_launcher()
    root = Path(root)
    lock = tomllib.loads((root / "config/toolchains.toml").read_text())
    runtime = tomllib.loads(runtime_config(root, path).read_text())
    checked = {}
    for role in ("python", "compute_python"):
        if role not in runtime:
            raise ValueError(f"Missing native interpreter configuration [{role}]")
        spec = runtime[role]
        if "executable" not in spec or spec["version"] != lock["python"]["version"]:
            raise ValueError(f"Unexpected {role} version in native configuration")
        python = native_python_path(spec["executable"])
        if python not in checked:
            checked[python] = native_python(python, spec["version"])[1]
        if role == "python" and (not python.samefile(sys.executable)
                or checked[python] != Path(sysconfig.get_path("purelib")).resolve()):
            raise ValueError(f"Invoke the configured native Python explicitly: {python}")
    if python_only:
        return runtime
    for name in ("julia", "cargo", "rustc"):
        spec = runtime[name]
        executable = host_executable(spec["executable"])
        wanted = lock["julia" if name == "julia" else "rust"]["version"]
        output = subprocess.check_output([executable, "--version"], cwd=root, text=True,
                                         env={**os.environ, "RUSTUP_AUTO_INSTALL":"0"}).split()
        prefix = ["julia","version",wanted] if name == "julia" else [name,wanted]
        if spec["version"] != wanted or output[:len(prefix)] != prefix:
            raise ValueError(f"Unexpected {name} version from {executable}: {' '.join(output)}")
    depots = runtime["julia_cache"]
    shared = depots.get("read_depots", [])
    if not isinstance(shared, list):
        raise ValueError("julia_cache.read_depots must be an array of absolute directories")
    for index, entry in enumerate([depots["depot"], *shared]):
        depot = Path(entry)
        if not depot.is_absolute() or ((index or require_depot) and not depot.is_dir()):
            raise ValueError(f"Invalid native Julia depot: {depot}")
    return runtime


def julia_depot_path(runtime, writable=None):
    configured = runtime["julia_cache"]
    paths = [str(writable)] if writable is not None else []
    # A trailing empty entry includes Julia's bundled system depots.
    return os.pathsep.join([*paths, configured["depot"], *configured.get("read_depots", []), ""])

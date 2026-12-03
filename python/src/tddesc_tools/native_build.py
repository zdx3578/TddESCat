"""Share native Cargo intermediates and pin exact release binaries in each checkout."""

import errno
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .toolchain import runtime_home

WORKERS = ("tddesc-stitch", "factor-kernel")


def cargo_target(root):
    override = os.environ.get("CARGO_TARGET_DIR") or os.environ.get("CARGO_BUILD_TARGET_DIR")
    if override:
        return (root / override).resolve()
    return runtime_home(root) / "cargo-target"


def pin_workers(source, checkout, objects):
    """Install byte-identical files without connecting a running build to mutable Cargo output."""
    destination = checkout / "target/release"
    destination.mkdir(parents=True, exist_ok=True)
    objects.mkdir(parents=True, exist_ok=True)
    with (objects / ".lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = set()
        with TemporaryDirectory(dir=objects) as staging, TemporaryDirectory(dir=destination) as links:
            for name in WORKERS:
                with (source / name).open("rb") as binary:
                    digest = hashlib.file_digest(binary, "sha256").hexdigest()
                    current.add(digest)
                    obj = objects / digest
                    if obj.exists():
                        with obj.open("rb") as check:
                            if hashlib.file_digest(check, "sha256").hexdigest() != digest:
                                raise ValueError(f"Corrupt pinned executable {obj}")
                    else:
                        binary.seek(0)
                        temp = Path(staging) / name
                        with temp.open("wb") as out:
                            shutil.copyfileobj(binary, out, 1024 * 1024)
                        with temp.open("rb") as check:
                            if hashlib.file_digest(check, "sha256").hexdigest() != digest:
                                raise RuntimeError(f"Cargo output changed while pinning {name}")
                        temp.chmod(0o555)
                        os.replace(temp, obj)
                target = Path(links) / name
                try:
                    os.link(obj, target)
                except OSError as exc:
                    if exc.errno not in (errno.EXDEV, errno.EOPNOTSUPP, errno.EPERM):
                        raise
                    shutil.copy2(obj, target)
            for name in WORKERS:
                path = Path(links) / name
                existing = destination / name
                if not existing.exists() or not path.samefile(existing):
                    os.replace(path, existing)
        # Clean only our own unreferenced executable objects. An older checkout
        # or an open executable keeps its own inode across a new publication.
        for obj in objects.iterdir():
            if (len(obj.name) == 64 and all(c in "0123456789abcdef" for c in obj.name)
                    and obj.name not in current and obj.stat().st_nlink == 1):
                obj.unlink()


def build_native_workers(root, runtime):
    target = cargo_target(root)
    target.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, RUSTC=runtime["rustc"]["executable"], RUSTUP_AUTO_INSTALL="0",
               CARGO_TARGET_DIR=str(target))
    # Cargo releases its own lock before this caller pins both executables.
    with (target / ".tddesc-build.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run([runtime["cargo"]["executable"], "build", "--release", "--locked",
                        "-p", "tddesc-stitch", "-p", "tddesc-factor-kernel"], cwd=root, env=env, check=True)
        if target != (root / "target").resolve():
            pin_workers(target / "release", root, target / "worker-objects")

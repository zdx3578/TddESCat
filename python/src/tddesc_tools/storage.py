"""Measure disk use at the end of a run without reading artifact contents."""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

from .isolation import write_public_bytes

DISK_REPORT = "disk-usage.json"
LOG_NAME = re.compile(r"\.log(?:\.\d+)?(?:\.(?:gz|zst|xz))?$")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def filesystem_usage(root):
    path = root
    while not path.exists() and path != path.parent:
        path = path.parent
    # BSD df reports 1024-byte blocks with -k. A fixed, absolute path
    # also keeps a leading hyphen in an output directory out of the options.
    unit = 1024 if sys.platform == "darwin" else 1
    flags = ["-k"] if unit == 1024 else ["-B1", "--"]
    result = subprocess.run(["df", "-P", *flags, path.absolute()], capture_output=True, text=True,
                            env={**os.environ, "LC_ALL": "C"}, timeout=5, check=True)
    device, capacity, used, available, _percent, mount = result.stdout.splitlines()[-1].split(maxsplit=5)
    return {"device": device, "mount": mount, "capacity_bytes": int(capacity)*unit,
            "used_bytes": int(used)*unit, "available_bytes": int(available)*unit}


def disk_usage(root):
    root = Path(root).absolute()
    totals = {name: dict(files=0, logical_bytes=0, allocated_bytes=0) for name in ("logs", "artifacts")}
    links = {}
    errors = []
    error_count = files = directories = symlinks = metadata_bytes = 0

    def failed(relative, error):
        nonlocal error_count
        error_count += 1
        if len(errors) < 8:
            errors.append({"path": str(relative), "error": str(error)})

    def add_file(kind, size, blocks):
        total = totals[kind]
        total["files"] += 1
        total["logical_bytes"] += size
        total["allocated_bytes"] += blocks * 512

    def walk(path, relative, *, parent=None):
        nonlocal files, directories, symlinks, metadata_bytes
        try:
            fd = os.open(path, DIRECTORY, dir_fd=parent)
        except OSError as error:
            failed(relative, error)
            return
        try:
            info = os.fstat(fd)
            directories += 1
            metadata_bytes += info.st_blocks * 512
            with os.scandir(fd) as entries:
                for entry in entries:
                    child = relative / entry.name
                    if child.parts == (DISK_REPORT,):
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError as error:
                        failed(child, error)
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        walk(entry.name, child, parent=fd)
                    elif stat.S_ISREG(info.st_mode):
                        files += 1
                        is_log = "logs" in relative.parts or LOG_NAME.search(entry.name) is not None
                        key = info.st_dev, info.st_ino
                        if info.st_nlink > 1 or key in links:
                            previous = links.get(key)
                            # An inode also referenced by an artifact belongs to
                            # the artifact total, irrespective of traversal order.
                            links[key] = (is_log and (previous is None or previous[0]),
                                          info.st_size, info.st_blocks)
                        else:
                            add_file("logs" if is_log else "artifacts", info.st_size, info.st_blocks)
                    else:
                        symlinks += int(stat.S_ISLNK(info.st_mode))
                        metadata_bytes += info.st_blocks * 512
        except (OSError, RecursionError) as error:
            failed(relative, error)
        finally:
            os.close(fd)

    walk(root, Path())
    for is_log, size, blocks in links.values():
        add_file("logs" if is_log else "artifacts", size, blocks)
    try:
        filesystem = filesystem_usage(root)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as error:
        failed(root, error)
        filesystem = None
    return {"schema_version": 1, "path": str(root), "measured_at": datetime.now(timezone.utc).isoformat(),
            "file_count": files, "unique_file_count": sum(group["files"] for group in totals.values()),
            "directory_count": directories, "symlink_count": symlinks,
            "logical_bytes": sum(group["logical_bytes"] for group in totals.values()),
            "allocated_bytes": metadata_bytes + sum(group["allocated_bytes"] for group in totals.values()),
            "metadata_allocated_bytes": metadata_bytes, **totals,
            "filesystem": filesystem, "scan_complete": error_count == 0,
            "error_count": error_count, "errors": errors}


def report_disk_usage(root):
    report = disk_usage(root)
    root = Path(report["path"])
    try:
        write_public_bytes(root, root / DISK_REPORT, (json.dumps(report, indent=2) + "\n").encode())
    except OSError as error:
        report["report_write_error"] = str(error)
    print("DISK_USAGE " + json.dumps(report), file=sys.stderr, flush=True)
    return report


@contextmanager
def record_disk_usage(root):
    parent = os.environ.get("TDDESC_STORAGE_PARENT")
    if parent and Path(root).resolve().is_relative_to(Path(parent)):
        yield
        return
    try:
        yield
    finally:
        report_disk_usage(root)

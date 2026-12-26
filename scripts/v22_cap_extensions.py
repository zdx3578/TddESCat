"""Install and verify the optional native CAP constructions in the shared runtime."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]
from scripts.v21_capture_identity import file_digest, action_category_identity
from tddesc_tools.toolchain import runtime_config

LOCK = ROOT/"config/v22_cap_extensions.json"


def require(ok, problem):
    if not ok:
        raise ValueError(problem)


def packages():
    return json.loads(LOCK.read_bytes())


def tree(folder):
    items = {}
    for path in sorted(folder.rglob("*")):
        require(not path.is_symlink(), "unexpected link in CAP modules")
        if path.is_file():
            items[str(path.relative_to(folder))] = file_digest(path)
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def location():
    return runtime_config(ROOT).parent/"v22-cap-extensions"/file_digest(LOCK)


def register(cache, fetch=False):
    directory = location()
    directory.parent.mkdir(exist_ok=True)
    if directory.exists():
        return identify()
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as temporary:
        root = Path(temporary)
        pkg = root/"pkg"
        pkg.mkdir()
        for tag, lock in packages().items():
            archive = cache/(tag+".tar.gz")
            if not archive.is_file() and fetch:
                url = lock["url"]
                require(url.startswith("https://github.com/homalg-project/") and url.endswith("/"+archive.name),
                        "invalid native extension source")
                subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "90", "-o", str(archive), url],
                               check=True)
            require(file_digest(archive) == lock["sha256"], "extension archive differs from lock: "+tag)
            with tarfile.open(archive) as stream:
                for item in stream:
                    require(item.name.split("/", 1)[0] == tag and (item.isfile() or item.isdir()),
                            "unexpected package member")
                    stream.extract(item, pkg, filter="data")
            require((pkg/tag/"PackageInfo.g").is_file(), "incomplete package: "+tag)
            require(tree(pkg/tag) == lock["tree"], "installed package content differs from release")
        root.rename(directory)
    return identify()


def identify():
    directory = location()
    pkg = directory/"pkg"
    require(pkg.is_dir() and not pkg.is_symlink() and {i.name for i in pkg.iterdir()} == set(packages()),
            "run scripts/v22_cap_extensions.py with the shared native runtime first")
    for tag, item in packages().items():
        require(not (pkg/tag).is_symlink() and tree(pkg/tag) == item["tree"], "changed native extension: "+tag)
    return dict(lock=file_digest(LOCK), package_root=str(directory), packages=packages())


def overlay(base, out):
    cfg = tomllib.loads(base.read_text())
    cfg["package_roots"].insert(0, identify()["package_root"])
    # Do not edit the default runtime or the identity of any running session.
    with out.open("x") as f:
        for k in ("schema_version", "executable", "package_roots"):
            print(k, "=", json.dumps(cfg[k]), file=f)
        print("[versions]", file=f)
        for k, v in cfg["versions"].items():
            print(k, "=", json.dumps(v), file=f)
    return action_category_identity(out, probe=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=location().parent.parent/"v22-cap-cache")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    print(json.dumps(register(args.cache, args.fetch), indent=2))

"""Self-contained zip launcher. This module only uses the Python standard library."""
import argparse
from hashlib import file_digest
import tomllib
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
from time import time_ns
import zipfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fingerprint(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, content):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(content, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def git(checkout, *args):
    return subprocess.run(["git", "-C", checkout, *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def unpack(archive, destination):
    # Never honor a path or permission from the archive for the checkout,
    # local launch settings, runtime links, or a previously computed result.
    with zipfile.ZipFile(archive) as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        members = manifest["files"]
        expected = {"manifest.json", *members}
        require(set(bundle.namelist()) == expected and len(bundle.namelist()) == len(expected)
                and {"__main__.py", "V22.ipynb", "source.bundle", "README.md"} <= set(members),
                "missing or repeated members in the Notebook package")
        for name in members:
            p = Path(name)
            require(p.as_posix() == name and not p.is_absolute() and ".." not in p.parts
                    and (name in ("__main__.py", "V22.ipynb", "source.bundle", "README.md")
                         or p.parts[0] in ("performance", "evidence")), "unsafe package path")
        destination.mkdir(parents=True, exist_ok=False)
        save(destination/"manifest.json", manifest)
        for name, stamp in members.items():
            path = destination/name
            path.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(name) as source, path.open("xb") as out:
                shutil.copyfileobj(source, out, length=1 << 20)
            require(path.stat().st_size == stamp["size"] and fingerprint(path) == stamp["sha256"],
                    "bad package member " + name)
    return manifest


def checkout(root, native, official, jobs):
    identity = read(root/"manifest.json")["identity"]
    runtime = native.resolve(strict=True)
    configuration = runtime/"runtime.local.toml"
    require(fingerprint(configuration) == identity["runtime_sha256"], "wrong native runtime")
    cfg = tomllib.loads(configuration.read_text())
    python = cfg["python"]["executable"]
    require(Path(python).samefile(sys.executable) and sys.prefix == sys.base_prefix,
            "start the package with its configured native Python")
    bundle = root/"source.bundle"
    repository = root/"checkout"
    repository.mkdir()
    git(repository, "init", "-q")
    git(repository, "bundle", "verify", str(bundle))
    git(repository, "fetch", "--quiet", "--no-tags", str(bundle), "HEAD")
    require(git(repository, "rev-parse", "FETCH_HEAD") == identity["commit"], "wrong bundle tip")
    git(repository, "checkout", "-q", "--detach", "FETCH_HEAD")
    require(git(repository, "rev-parse", "HEAD^{tree}") == identity["tree"], "different checkout tree")
    (root/".runtime").mkdir()
    (root/".runtime/TddESCat").symlink_to(runtime, target_is_directory=True)
    (repository/"target").symlink_to(runtime/"cargo-target", target_is_directory=True)
    require(not git(repository, "status", "--porcelain"), "fresh checkout is dirty")
    save(root/"local.json", dict(python=python, native=str(runtime), bundle=str(official.resolve(strict=True)),
                                 jobs=jobs))


class Session:
    """One fresh output directory for each pass over the Notebook."""
    def __init__(self, root, mode):
        self.root = root.resolve(strict=True)
        self.repository = self.root/"checkout"
        self.manifest = read(self.root/"manifest.json")
        self.settings = read(self.root/"local.json")
        self.identity = self.manifest["identity"]
        self.mode = mode
        require(mode in ("check", "all"), "unknown replay mode")
        self.start = time_ns()
        self.output = self.root/"results"/str(self.start)
        self.output.mkdir(parents=True, exist_ok=False)
        self.done = []
        self.plan = self.identity["stages"]
        self.active = True

    def call(self, key, *args):
        profile = self.output/(key+".log")
        argv = [self.settings["python"], "-B", "scripts/v22_notebook.py", *map(str, args)]
        metadata = dict(command=argv, started_ns=time_ns(), free=shutil.disk_usage(self.output).free)
        save(self.output/(key+".start.json"), metadata)
        print(key, profile, flush=True)
        with profile.open("xb") as out:
            result = subprocess.run(argv, cwd=self.repository, stdout=out, stderr=subprocess.STDOUT)
        metadata.update(ended_ns=time_ns(), returncode=result.returncode, log=fingerprint(profile),
                        remaining=shutil.disk_usage(self.output).free)
        save(self.output/(key+".end.json"), metadata)
        self.active = result.returncode == 0
        result.check_returncode()

    def inspect(self):
        require(not self.done and self.active and not (self.output/"preflight.start.json").exists(),
                "start a new Notebook session")
        for name in ("__main__.py", "V22.ipynb"):
            require(fingerprint(self.root/name) == self.manifest["files"][name]["sha256"],
                    "changed Notebook or runner")
        require(git(self.repository, "rev-parse", "HEAD") == self.identity["commit"]
                and not git(self.repository, "status", "--porcelain"), "unsealed checkout")
        self.call("preflight", "probe", "--expected", self.root/"manifest.json",
                  "--bundle", self.settings["bundle"], "--output", self.output/"preflight")
        self.done.append("preflight")
        print(self.identity["commit"], self.identity["versions"], self.mode, flush=True)

    def stage(self, stage):
        steps = ["preflight"] + self.plan
        require(self.active and self.done == steps[:steps.index(stage)] and stage != "preflight",
                "Notebook stages must follow the frozen order")
        source = self.identity["dependencies"].get(stage)
        args = ["stage", "--stage", stage, "--output", self.output/stage, "--bundle", self.settings["bundle"]]
        if self.settings["jobs"] is not None:
            args.extend(("--jobs", str(self.settings["jobs"])))
        if source:
            args.extend(("--source", self.output/source))
        if self.mode == "all":
            self.call(stage, *args)
            status = read(self.output/stage/"status.json")
            require(status["stage"] == stage and status["complete"] is True
                    and status["manifest"] == fingerprint(self.output/stage/"manifest.json")
                    and read(self.output/stage/"manifest.json")["verifier"]["commit"] == self.identity["commit"],
                    "incomplete, stale, or foreign stage")
            print(status["summary"], flush=True)
        else:
            print("未执行", stage, "上游", source, flush=True)
        self.done.append(stage)

    def finish(self):
        require(self.active and self.done == ["preflight"] + self.plan
                and not git(self.repository, "status", "--porcelain"), "incomplete Notebook run")
        status = dict(mode=self.mode, started_ns=self.start, ended_ns=time_ns(),
                      commit=self.identity["commit"], clean_start=True, planned=self.plan,
                      completed=self.plan if self.mode == "all" else [], all_stages=self.mode == "all")
        save(self.output/"run.json", status)
        print(self.output, status, flush=True)
        return status

    def package_again(self, path):
        args = ["build", "--output", path, "--bundle", self.settings["bundle"]]
        if self.settings["jobs"] is not None:
            args.extend(("--jobs", str(self.settings["jobs"])))
        if self.mode == "all":
            for stage in self.plan:
                args.extend(("--evidence", self.output/stage))
        self.call("rebuild", *args)


def execute(root, mode):
    book = read(root/"V22.ipynb")
    namespace = dict(V22_ROOT=root, V22_MODE=mode)
    for i, cell in enumerate(book["cells"]):
        if cell["cell_type"] == "code":
            code = "".join(cell["source"])
            exec(compile(code, f"V22.ipynb/{i}", "exec"), namespace)
    return namespace["session"].output


def main():
    parser = argparse.ArgumentParser(description="Rebuild the pinned repository and execute the Notebook cells.")
    parser.add_argument("--workspace", type=Path, required=True, help="fresh independent checkout directory")
    parser.add_argument("--runtime", type=Path, required=True, help="shared native TddESCat runtime")
    parser.add_argument("--bundle", type=Path, required=True, help="official offline game installation")
    parser.add_argument("--jobs", type=int)
    parser.add_argument("--mode", choices=("check", "all"), default="check")
    options = parser.parse_args()
    root = options.workspace.resolve()
    require(options.jobs is None or options.jobs > 0, "positive job count required")
    require(not any(root.is_relative_to(path.resolve()) for path in (options.runtime, options.bundle)),
            "checkout cannot be inside the runtime or the official package")
    archive = Path(sys.argv[0]).resolve(strict=True)
    start = time_ns()
    unpack(archive, root)
    checkout(root, options.runtime, options.bundle, options.jobs)
    save(root/"startup.json", dict(started_ns=start, checked_out_ns=time_ns(),
                                   archive=fingerprint(archive), machine=os.uname().nodename))
    execute(root, options.mode)


if __name__ == "__main__":
    main()

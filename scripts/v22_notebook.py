"""Package a committed build and run a clean, offline Notebook startup."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import time_ns
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]

from scripts.v21_capture_identity import capture_identity, COMMON_PROFILE, action_category_identity
from scripts.v21_collect import plan
from scripts.v22_acceptance import PROFILE, STAGES, read as toml, git, validate
from scripts.v22_cap_extensions import identify
from scripts.v22_notebook_bootstrap import fingerprint, read, require, save
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tddesc_tools.toolchain import runtime_home, runtime_config
from tests.bench.v21_quotient_live import verify_bundle


def sequence(stages):
    fixed = ["regression", "replay", "public50", "intervention"]
    last = ["public300", "transfer"]
    require(len(stages) == len(set(stages)) and set(fixed+last) <= set(stages), "incomplete stage list")
    ordered = fixed+[s for s in stages if s not in fixed+last]+last
    dependencies = {"intervention": "public50", "constructions": "derived", "refine": "derived",
                    "transfer": "public300"}
    for item, source in dependencies.items():
        require(source in ordered and item in ordered and ordered.index(source) < ordered.index(item),
                "missing prerequisite for "+item)
    return ordered, dependencies


def identity(bundle):
    validate(PROFILE, toml(PROFILE))
    stages, dependencies = sequence(STAGES)
    require("methods" in stages or not (ROOT/"scripts/v22_method_trials.py").exists(),
            "generator trials missing from the Notebook")
    help_text = subprocess.check_output([sys.executable, "-B", "scripts/v22_acceptance.py", "--help"],
                                        cwd=ROOT, text=True)
    require(all(arg in help_text for arg in ("--source", "--profile", "--stage", "--output", "--jobs", "--bundle"))
            and all(stage in help_text for stage in stages), "different acceptance CLI")
    games, _ = plan()
    verify_bundle(bundle, games)
    launch = capture_identity(bundle, games, profile=COMMON_PROFILE)
    native = action_category_identity(probe=True)
    require(native == launch["native_action_category"], "different GAP kernel")
    extensions = identify()
    build = launch["launch_build"]
    config = build.pop("runtime_config")
    require(config["sha256"] == fingerprint(runtime_config(ROOT)), "native runtime changed")
    version = dict(build["toolchains"], **dict(zip(("gap", "cap", "finsets_for_cap"), native["versions"], strict=True)))
    return dict(commit=launch["commit"], tree=git("rev-parse", "HEAD^{tree}"), versions=version,
                stages=stages, dependencies=dependencies, runtime_sha256=config["sha256"],
                profile=fingerprint(PROFILE), game_ids=games, official=launch["official"],
                solver=launch["agent"], suite=launch["suite"], build=build, backend=native,
                extensions=dict(lock=extensions["lock"], packages=extensions["packages"]))


def markdown(text):
    return dict(cell_type="markdown", metadata={}, source=text.splitlines(keepends=True))


def code(text):
    compile(text, "V22.ipynb", "exec")
    return dict(cell_type="code", execution_count=None, outputs=[], metadata={}, source=text.splitlines(keepends=True))


def notebook(pin):
    cells = [markdown("# V22 原生重放\n固定提交 `"+pin["commit"]+"`。运行前先用单包在空目录建立独立仓库。"
                      "默认只做启动验证。在新会话首行设置 `V22_MODE = 'all'` 执行所有阶段。"),
             code('from pathlib import Path\nimport runpy\n'
                  'root = Path(globals().get("V22_ROOT", Path.cwd())).resolve()\n'
                  'Session = runpy.run_path(str(root / "__main__.py"))["Session"]\n'
                  'session = Session(root, globals().get("V22_MODE", "check"))\n'
                  'session.inspect()'),
             markdown("## 同一构建逐阶段执行\n每一步调用冻结的验收入口。上游未完成时停止，不会替换原记录。")]
    for stage in pin["stages"]:
        cells.append(code(f'session.stage("{stage}")'))
    cells.extend([markdown("## 结果与复跑\n检查 `run.json` 的已执行阶段。完整实发和迁移的证据分开保存。"),
                  code('result = session.finish()'),
                  markdown("若要重新打包，可在新单元执行 `session.package_again(root / 'V22-repeat.pyz')`。"
                           "新包会另建干净目录再验启动。")])
    for i, cell in enumerate(cells):
        cell["id"] = f"v22-{i:02d}"
    return dict(nbformat=4, nbformat_minor=5, metadata=dict(
        kernelspec=dict(name="python3", display_name="Python 3", language="python"),
        language_info=dict(name="python", version=pin["versions"]["python"])), cells=cells)


def monitored(name, output, argv, *, env=None):
    record = dict(command=argv, start_ns=time_ns(), host=platform.node(), interpreter=sys.executable)
    save(output/(name+".command.json"), record)
    log = output/(name+".log")
    with log.open("xb") as stream:
        with subprocess.Popen(argv, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, env=env) as process:
            with watch_resources(output, process.pid, name):
                result = process.wait()
    record.update(returncode=result, end_ns=time_ns(), log=fingerprint(log))
    save(output/(name+".result.json"), record)
    if result:
        raise subprocess.CalledProcessError(result, argv)


def probe(args):
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    expected = read(args.expected)["identity"]
    actual = identity(args.bundle.resolve(strict=True))
    save(out/"observed.json", actual)
    require(actual == expected, "different source, toolchain, native libraries, or official game pins")
    assert_codes = ('import sys;sys.path[:0]=["python/src","scripts","."];'
                    'import unittest;unittest.main(module=None,argv=["test","-v","tests.python.test_v22_acceptance",'
                    '"tests.python.test_v22_transfer_runtime","tests.python.test_v22_transfer"])')
    monitored("python", out, [sys.executable, "-B", "-c", assert_codes])
    native = runtime_paths(ROOT)
    argv = julia_command(ROOT, native, "-O0", "--compiled-modules=existing", "--compile=min",
                         "tests/julia/v22_transfer.jl")
    monitored("julia", out, argv, env=julia_environment(native))
    require(git("rev-parse", "HEAD") == expected["commit"] and not git("status", "--porcelain"),
            "checkout changed during startup")
    save(out/"startup.json", dict(verified=True, commit=actual["commit"], versions=actual["versions"]))


def run_stage(args):
    out = args.output.resolve()
    require(not out.exists() and out.name == args.stage, "new stage directory required")
    argv = [sys.executable, "-B", "scripts/v22_acceptance.py", "--profile", "config/v22_public25.toml",
            "--stage", args.stage, "--bundle", str(args.bundle.resolve(strict=True)), "--output", str(out)]
    if args.jobs is not None:
        argv += ["--jobs", str(args.jobs)]
    if args.source is not None:
        argv += ["--source", str(args.source.resolve(strict=True))]
    monitored("acceptance-"+args.stage, out.parent, argv)


def report_files(paths, pin):
    """Keep command timing, toolchain identity and status. Raw public runs stay in their original folders."""
    result = {}
    for folder in paths:
        root = folder.resolve(strict=True)
        status, manifest = read(root/"status.json"), read(root/"manifest.json")
        stage = status["stage"]
        require(stage == manifest["stage"] and stage in pin["stages"]
                and manifest["verifier"]["commit"] == pin["commit"] and not manifest["verifier"]["dirty"]
                and manifest["source_tree"] == pin["tree"] and manifest["profile"] == pin["profile"]
                and (not status["complete"] or status["manifest"] == fingerprint(root/"manifest.json")),
                "foreign stage or unsealed evidence")
        prefix = f"evidence/{stage}-{status['started_ns']}/"
        selected = [root/"manifest.json", root/"status.json"]
        for pattern in ("*.command.json", "checks/*/receipts/timing.json", "*/checks/*/receipts/timing.json",
                        "checks/receipts.json", "summary.json", "resources-*.jsonl"):
            selected.extend(root.glob(pattern))
        for path in selected:
            name = prefix+path.relative_to(root).as_posix()
            require(name not in result and path.is_file() and not path.is_symlink()
                    and path.resolve().is_relative_to(root), "repeated or redirected stage output")
            result[name] = path
    return result


def archive(path, pin, files):
    members = {name: dict(size=p.stat().st_size, sha256=fingerprint(p)) for name, p in files.items()}
    require(not path.exists(), "output archive already exists")
    with zipfile.ZipFile(path, "x") as package:
        package.writestr("manifest.json", json.dumps(dict(schema=22, identity=pin, files=members),
                                                   indent=2, ensure_ascii=False)+"\n")
        for name, source in sorted(files.items()):
            compression = zipfile.ZIP_STORED if name == "source.bundle" else zipfile.ZIP_DEFLATED
            package.write(source, name, compress_type=compression)
    with zipfile.ZipFile(path) as package:
        require(package.testzip() is None, "damaged delivery archive")


INSTRUCTIONS = """# V22 原生 Notebook

使用构建时配置的原生 Python 和独立的新目录。指定已有的共享运行时和官方离线目录。

```sh
"$P" -B V22.pyz --workspace "$NEW" --runtime "$RUNTIME" --bundle "$OFFICIAL" --mode check
"$P" -B V22.pyz --workspace "$NEW_FULL" --runtime "$RUNTIME" --bundle "$OFFICIAL" --mode all
```

第一条命令会验证版本、构建、官方文件和原生服务，启动 Python 与 Julia 检查。
第二条命令会发起全部阶段的真实交互，默认并行度由统一配置和当前资源决定，可用 `--jobs` 降低并发。
解开后也可在该目录用 Jupyter 打开 `V22.ipynb`，按顺序运行全部单元。
每次执行独立写入 `results`。本包不携带官方游戏程序、用户密钥或外部运行时。
`manifest.json` 列出版本与摘要。启动检查、资源样本和可选的阶段统计不代替正式公测。
重新打包请用 Notebook 最后说明中的命令。正式运行会同时保留新运行的阶段清单与耗时。
"""


def build(args):
    target = args.output.resolve()
    require(not target.exists() and not target.is_relative_to(ROOT), "choose a fresh archive outside the checkout")
    target.parent.mkdir(parents=True, exist_ok=True)
    shared = runtime_home(ROOT).resolve(strict=True)
    workspace = (args.workspace or shared.parents[1]/"worktree"/("TddESCat-v22-replay-"+str(time_ns()))).resolve()
    official = args.bundle.resolve(strict=True)
    require(not workspace.exists() and not target.is_relative_to(official)
            and not workspace.is_relative_to(ROOT), "new checkout outside source and official game package required")
    pin = identity(official)
    print("commit", pin["commit"], "check", workspace, flush=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        directory = Path(tmp)
        source = directory/"source.bundle"
        git("-c", "pack.threads=2", "-c", "pack.windowMemory=64m", "bundle", "create", str(source), "HEAD")
        require(git("bundle", "list-heads", str(source)).split() == [pin["commit"], "HEAD"], "different source tip")
        save(directory/"V22.ipynb", notebook(pin))
        (directory/"README.md").write_text(INSTRUCTIONS, encoding="utf-8")
        files = {"__main__.py": ROOT/"scripts/v22_notebook_bootstrap.py", "source.bundle": source,
                 "README.md": directory/"README.md", "V22.ipynb": directory/"V22.ipynb"}
        files.update(report_files(args.evidence, pin))
        package = directory/"probe.pyz"
        archive(package, pin, files)
        command = [sys.executable, "-B", str(package), "--workspace", str(workspace),
                   "--runtime", str(shared), "--bundle", str(official), "--mode", "check"]
        if args.jobs is not None:
            command += ["--jobs", str(args.jobs)]
        subprocess.run(command, cwd=directory, check=True)
        checks, = (workspace/"results").glob("*/run.json")
        report = read(checks)
        require(report["mode"] == "check" and report["clean_start"] and not report["completed"]
                and read(checks.parent/"preflight/startup.json")["verified"], "incomplete clean checkout startup")
        files["performance/checkout.json"] = workspace/"startup.json"
        for path in checks.parent.rglob("*"):
            if path.is_file():
                files["performance/"+path.relative_to(checks.parent).as_posix()] = path
        require(git("rev-parse", "HEAD") == pin["commit"] and not git("status", "--porcelain"),
                "checkout changed during packaging")
        validated = directory/"verified.pyz"
        archive(validated, pin, files)
        target.hardlink_to(validated)
    print("package", target, fingerprint(target), target.stat().st_size, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("build", "probe", "stage"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--output", required=True, type=Path)
        cmd.add_argument("--bundle", required=True, type=Path)
        cmd.add_argument("--jobs", type=int)
        if name == "build":
            cmd.add_argument("--workspace", type=Path)
            cmd.add_argument("--evidence", type=Path, action="append", default=[])
        if name == "probe":
            cmd.add_argument("--expected", type=Path, required=True)
        if name == "stage":
            cmd.add_argument("--stage", choices=STAGES, required=True)
            cmd.add_argument("--source", type=Path)
    args = parser.parse_args()
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be positive")
    {"build": build, "stage": run_stage, "probe": probe}[args.action](args)


if __name__ == "__main__":
    main()

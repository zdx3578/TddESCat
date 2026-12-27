"""Read live attempt snapshots, or inspect one named capability. No game or solver access."""
import argparse
from collections import Counter
import json
from pathlib import Path
from time import sleep

from scripts.v22_health_catalog import catalog, coverage
from scripts.v22_live_health import VERSION


def snapshots(path):
    if path.is_file():
        yield path
        return
    base = path/"captures" if (path/"captures").is_dir() else path
    # A full run has captures/game/game[/transport-retry]/grade. Do not recurse through public blobs.
    for depth in range(4):
        yield from base.glob("*/"*depth+"grade/step-health/latest.json")
    if path.name == "step-health" and (path/"latest.json").is_file():
        yield path/"latest.json"


def fraction(scores, key):
    value = scores.get(key)
    if not value or not value["trials"]:
        return "未知"
    return f'{value["hits"]}/{value["trials"]}'


def describe(info, key=None):
    if info.get("status") == "monitor_gap":
        return "监控中断，最后确认 " + str(info["sequence"]) + "，" + info["reason"]
    if info["version"] != VERSION or info["capabilities"]["contract"] != catalog()["digest"]:
        raise ValueError("监控版本或验收目录不匹配")
    scores = info["rates"]
    lines = [f'{info["game"]} 第 {info["steps"]} 步 ' +
             ("已读至末尾，待独立验收" if info["status"] == "observed_tail" else "观察中")]
    if key:
        current = coverage(scores, info["requests"], expanded=True)["tasks"][key]
        lines.append(current["name"] + "，" + current["review"])
        lines.append(current["check"])
        lines.append("  ".join(name+" "+fraction(scores, name) for name in current["rates"])
                     or "本项无单步比率")
        lines.append("内核调用  " + (str(current["requests"]) if current["requests"] else "未观察到"))
        return "  ".join(lines)
    labels = [("局部多格", "local_multi"), ("最终多格", "final_multi"), ("稳定", "stable_group"),
              ("初次动作多格", "first_action_multi"), ("新参数多格", "new_parameter_multi"),
              ("已用命令遇新输入多格", "known_command_new_input_multi"),
              ("换位", "translated"), ("算子", "programs"), ("控制", "control"),
              ("控制且整屏", "control_and_frame"), ("计划到期", "goal_due")]
    lines.extend(label+" "+fraction(scores, field) for label, field in labels)
    warnings = []
    for name, state in info["signals"].items():
        if "/" in name:
            continue
        if state["trend"] == "worsening_twice":
            windows = "→".join(map(str, reversed(state["failures_latest_first"])))
            warnings.append(f"{name} 三窗错数 {windows}")
        elif state["streak"]:
            warnings.append(f'{name} 从第 {state["first_failure"]} 步连错 {state["streak"]} 次')
    if warnings:
        lines.append("待查 " + "，".join(warnings))
    if info["open_bindings"]:
        lines.append("待同一绑定复查 " + str(dict(Counter(x["metric"] for x in info["open_bindings"]))))
    recent = info.get("latest_check") or {}
    watch = recent.get("capacity_watch")
    if watch:
        lines.append(f'在库规则 {watch["active"]}  {watch["state"]}')
    for key, reading in recent.get("growth_review", {}).items():
        if reading["status"] in ("lower", "lower_twice", "lost_observations"):
            series = "→".join(f'{row["hits"]}/{row["trials"]}' for row in reversed(reading["windows"]))
            lines.append(f'{key} 扩容同窗 {series}')
    return "  ".join(lines)


def follow(path, key, watching):
    seen = {}
    while True:
        for file in sorted(set(snapshots(path))):
            try:
                stat = file.stat()
                signature = stat.st_ino, stat.st_mtime_ns, stat.st_size
                if signature == seen.get(file):
                    continue
                info = json.loads(file.read_bytes())
                attempt = "重试" if "transport-retry" in file.parts else "初次"
                print(attempt, describe(info, key), file, flush=True)
                seen[file] = signature
            except (OSError, KeyError, TypeError, ValueError) as error:
                print(file, "无法核对", str(error), flush=True)
                if not watching:
                    return 1
        if not watching:
            if not seen:
                print("尚未发现快照", path)
            return int(not seen)
        sleep(0.25)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="验收输出目录、尝试目录或 latest.json")
    parser.add_argument("--watch", action="store_true", help="持续显示变化，按 Ctrl+C 退出")
    parser.add_argument("--task", choices=list(catalog()["tasks"]), help="验收目录编号")
    args = parser.parse_args()
    try:
        return follow(args.path, args.task, args.watch)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

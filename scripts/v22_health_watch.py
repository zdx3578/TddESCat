"""Read live attempt snapshots, or inspect one named capability. No game or solver access."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from time import sleep

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root/"python/src"), str(root), str(root/"scripts")]

from scripts.v22_health_catalog import catalog, coverage, reviewed_rates
from scripts.v22_live_health import VERSION


def snapshots(path):
    if path.is_file():
        yield path
        return
    base = path/"captures" if (path/"captures").is_dir() else path
    # A full run has captures/game/game[/transport-retry]/grade. Do not recurse through public blobs.
    for depth in range(4):
        yield from base.glob("*/"*depth+"grade/step-health/latest.json")
    if base != path:
        yield from (path/"checks").glob("*/health.json")
    if path.name == "step-health" and (path/"latest.json").is_file():
        yield path/"latest.json"


def fraction(scores, key):
    value = scores.get(key)
    if not value or not value["trials"]:
        return "未知"
    return f'{value["hits"]}/{value["trials"]}'


def calibration(part):
    """Compare only settled, same-domain distributions on their original event."""
    if part is None:
        return None
    from scripts.v22_health import identity, require
    from scripts.v22_special_effects import summarize

    table = part["tasks"]["52"]
    audit = summarize("52", table["events"], part["steps"], part["width"])
    require(identity(audit) == identity(table), "changed circuit calibration or first regression")
    score = audit.get("brier")
    if score is None:
        return None
    return dict(score, worse=audit["counts"]["worse"], first=audit["first_regression"],
                selected=audit.get("selected_brier"), independent=audit.get("independent_brier"))


def probability_report(value):
    if value is None:
        return "概率误差 未知"
    message = (f'概率误差 Brier {value["brier"]:.6f}，基线 {value["baseline_brier"]:.6f}，'
               f'同域退化 {value["worse"]}/{value["events"]}')
    if value["first"]:
        message += f'，首次退化第 {value["first"]["step"]} 步'
    if value.get("selected"):
        selected = value["selected"]
        message += f'，采用分布 {selected["brier"]:.6f}（{selected["events"]} 次）'
        independent = value.get("independent")
        message += (f'，独立复用 {independent["events"]} 次，相对原混合改善 '
                    f'{independent["gain_over_original"]:.6f}' if independent else '，独立复用未知')
    return message


def reviewed_snapshot(file, report):
    """A retry or another build must never settle a different attempt's live readings."""
    game = file.parent.name
    if game != report["game"] or file.parent.parent.name != "checks":
        raise ValueError("独立报告游戏标识不一致")
    collection = file.parents[2]/"captures"/game/game
    matches = []
    for path in snapshots(collection):
        live = json.loads(path.read_bytes())
        if (live.get("status") == "observed_tail" and live.get("steps") == report["actions"]
                and all(live[k] == report[k] for k in ("game", "version", "chain", "totals", "requests",
                                                        "capabilities", "rates"))):
            matches.append(live)
    if len(matches) != 1:
        raise ValueError("独立报告缺少匹配的唯一末步快照")
    reading = report.get("relations")
    if reading and (reading["game"] != game or reading["rates"] != reviewed_rates(reading["counts"])):
        raise ValueError("独立报告读数与分母不符")
    from scripts.v22_settled_effects import reviewed
    feedback = latency = None
    status = file.with_name("status.json")
    if status.is_file():
        record = json.loads(status.read_bytes())
        from scripts.v22_collection_io import read_health
        from scripts.v14_public_prefix import read_public_file
        root = file.parents[2]
        start = "captures/collection-start.json"
        seal = json.loads(read_public_file(root, start)[0]) if (root/start).is_file() else {}
        require_game = record["game"] == game and read_health(root, record, seal) == report
        if not require_game:
            raise ValueError("反馈与实收分属不同尝试")
        if record.get("review_latency"):
            from scripts.v22_review_timing import checked
            latency = checked(file.with_name("review-latency.json"), record["review_latency"], report)["totals"]
        feedback = record.get("reflection", {}).get("feedback_effects")
        if feedback is not None:
            from scripts.v22_settled_effects import diagnostic
            original = json.loads(file.with_name("reflection.json").read_bytes())
            if diagnostic(original["feedback_effects"], report) != feedback:
                raise ValueError("反馈来源或分母与实收不符")
    effects = reviewed(report, feedback)
    repairs = None
    if "phase_consumption" in report and "proof_effects" in report:
        table = report["proof_effects"]["tasks"]["61"]
        repairs = dict(table["counts"], pending=len(table["pending"]))
    return dict(matches[0], status="reviewed", relations=reading, effects=effects, repairs=repairs, latency=latency,
                self_audit=forecast_audit(game, report.get("self_effects")),
                calibration=calibration(report.get("special_effects")))


def forecast_audit(game, section):
    if section and section["enabled"]:
        from scripts.v22_health import identity, require
        from scripts.v22_self_effects import summarize
        restored = summarize(game, section["steps"], section["width"])
        require(identity(restored) == identity(section["tasks"]["65"]), "changed diagnostic trend")
        return dict(counts=restored["counts"], first=restored["first_error"])


def delays(totals):
    values = []
    for stage, name in (("diagnosed", "诊断"), ("adjudicated", "裁决"), ("disposition", "请求处置"),
                        ("reviewed", "独立复核")):
        sample = totals[stage]
        wall, lag = sample["elapsed"], sample["lag"]
        times = "/".join(f"{wall[k]:.1f}" for k in ("median_ms", "p95_ms", "max_ms")) if wall else "未知"
        steps = "/".join(str(lag[k]) for k in ("median", "p95", "maximum")) if lag else "未知"
        values.append(f'{name} {times} ms，滞后 {steps} 步，未知 {sample["unknown"]}/{sample["due"]}')
    return "回执后中位/P95/最大  " + "  ".join(values)


def describe(info, key=None):
    if info.get("status") == "monitor_gap":
        return "监控中断，最后确认 " + str(info["sequence"]) + "，" + info["reason"]
    if info["version"] != VERSION or info["capabilities"]["contract"] != catalog()["digest"]:
        raise ValueError("监控版本或验收目录不匹配")
    scores = info["rates"]
    stage = {"observed_tail": "已读至末尾，待独立验收", "reviewed": "已逐步复核",
             "prefix_checked": "前缀已复核，整批待验收"}
    lines = [f'{info["game"]} 第 {info["steps"]} 步 ' +
             stage.get(info["status"], "观察中")]
    if info.get("latency") and key in (None, "02", "03", "75", "77"):
        lines.append(delays(info["latency"]))
    if key in (None, "65"):
        audited = info.get("self_audit")
        pending = (info.get("latest_check") or {}).get("self_forecast")
        if audited:
            counts, first = Counter(audited["counts"]), audited["first"]
            lines.append(f'独立预警命中 {counts["true_alarm"]}，误报 {counts["false_alarm"]}，漏报 {counts["missed"]}')
            if first:
                lines.append(f'首错第 {first["step"]} 步 {first["task"]} {first["outcome"]}')
        elif pending:
            lines.append(f'窗前预警 {pending["status"]} {pending["alarms"]}，疑似漏报 {pending["missed"]}，'
                         f'疑似误报 {pending["false"]}，待核父本及独立组')
    if key:
        current = coverage(scores, info["requests"], expanded=True)["tasks"][key]
        lines.append(current["name"] + "，" + current["review"])
        lines.append(current["check"])
        lines.append("  ".join(name+" "+fraction(scores, name) for name in current["rates"])
                     or "本项无单步比率")
        if current["reviewed"]:
            if info["status"] in ("reviewed", "prefix_checked"):
                rates = dict((info.get("relations") or {}).get("rates", {}), **info.get("effects", {}))
                lines.append("实收后复算  " + "  ".join(
                    name+" "+(fraction(rates, name) if name in rates else "待复核") for name in current["reviewed"]))
            else:
                lines.append("待实收后复算  " + "  ".join(current["reviewed"]))
        if key == "52" and info["status"] in ("reviewed", "prefix_checked"):
            lines.append(probability_report(info.get("calibration")))
        lines.append("内核调用  " + (str(current["requests"]) if current["requests"] else "未观察到"))
        return "  ".join(lines)
    labels = [("变化精确", "final_precision"), ("变化召回", "final_recall"),
              ("过程精确", "phase_precision"), ("已预测过程召回", "phase_recall"), ("全部过程召回", "phase_all_recall"),
              ("参与召回", "participation_recall"), ("返回召回", "return_recall"),
              ("对象变化", "object_change"), ("对象保持", "object_hold"),
              ("混合整组", "object_mixed"), ("对象及过程", "object_and_process"),
              ("局部多格", "local_multi"), ("最终多格", "final_multi"), ("稳定", "stable_group"),
              ("初次动作多格", "first_action_multi"), ("新参数多格", "new_parameter_multi"),
              ("已用命令遇新输入多格", "known_command_new_input_multi"),
              ("换位", "translated"), ("算子", "programs"), ("控制", "control"),
              ("控制且整屏", "control_and_frame"), ("计划到期", "goal_due")]
    lines.extend(label+" "+fraction(scores, field) for label, field in labels)
    if info.get("calibration"):
        lines.append(probability_report(info["calibration"]))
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
    saved = info.get("repairs")
    if saved and saved.get("failure_uses"):
        lines.append(f'相位原问题通过后继验证 {saved["closed_problems"]}/{saved["failure_uses"]}，'
                     f'部分验证 {saved["partial_problems"]}，成员 {fraction(info["effects"], "phase_member_verified")}，'
                     f'待核 {saved["pending"]}，再错 {saved["reopened"]}，'
                     f'独立再用 {saved["reused_versions"]} 版，实际 {saved["reuse_events"]} 次签发')
    recent = info.get("latest_check") or {}
    foundation = recent.get("foundation") or {}
    for name, point in foundation.get("endpoint", {}).get("first_by_origin", {}).items():
        lines.append(f"{name} 残留首错 {tuple(point)}")
    for key, alert in (recent.get("foundation_alerts") or {}).items():
        spans = "→".join(f'{w["hits"]}/{w["trials"]}' for w in alert["windows"])
        lines.append(f'{key} 恶化 {spans} 首错第 {alert["first_failure"]} 步')
    watch = recent.get("capacity_watch")
    if watch:
        lines.append(f'在库规则 {watch["active"]}  {watch["state"]}')
    for key, reading in recent.get("growth_review", {}).items():
        if reading["status"] in ("lower", "lower_twice", "lost_observations"):
            series = "→".join(f'{row["hits"]}/{row["trials"]}' if row["trials"] else "未知"
                              for row in reversed(reading["windows"]))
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
                if file.name == "health.json":
                    info = reviewed_snapshot(file, info)
                    attempt = "独立复算"
                else:
                    attempt = "重试" if "transport-retry" in file.parts else "初次"
                print(attempt, describe(info, key), file, flush=True)
                seen[file] = signature
            except BrokenPipeError:
                # A terminal reader such as head may intentionally stop before the last game.
                return 0
            except (OSError, KeyError, TypeError, ValueError) as error:
                print(file, "无法核对", str(error), flush=True)
                if not watching:
                    return 1
        if not watching:
            if not seen:
                print("尚未发现快照", path)
            return int(not seen)
        sleep(0.25)


def prefix(path, through, key):
    from scripts.v22_prefix_review import review_prefix
    result = review_prefix(path, through)
    if result["status"] == "unavailable":
        pending = result["waiting"]
        print(f'待核第 {through} 步，已找到 {pending["available"]} 步材料，缺少 {pending["missing"]}')
        return 2
    info = dict(result["health"], self_audit=forecast_audit(result["game"], result["self_effects"]),
                calibration=calibration(result["special_effects"]))
    print(describe(info, key), "待裁决", len(result["pending"]), "检查点", result["checkpoint"])
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="验收输出目录、尝试目录或 latest.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", action="store_true", help="持续显示变化，按 Ctrl+C 退出")
    mode.add_argument("--through", type=int, help="从单次 public 目录独立复核到第 N 个普通动作")
    parser.add_argument("--task", choices=list(catalog()["tasks"]), help="验收目录编号")
    args = parser.parse_args()
    try:
        if args.through is not None:
            return prefix(args.path, args.through, args.task)
        return follow(args.path, args.task, args.watch)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

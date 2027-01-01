"""只读复核公开历史上的程序撤证。保持命令和成对生成器固定，分支没有控制权。"""
from collections import Counter
from copy import copy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys

from scripts.v22_failure_algebra import require
from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_native import native
from scripts.v22_meta_sources import SourceLearning
from tests.bench.v21_unseen_protocol import RESET, canonical
from tests.bench.v22_failure_teaching import games, records


def branch(original, verify):
    """只共享不变对象与无记忆的有限映射核验，分支不用原账本的信用。"""
    duplicate = SourceLearning(original.positions.grid, verify)
    duplicate.active = {c: replace(x, proofs=x.proofs.copy()) for c, x in original.active.items()}
    duplicate.rejected = original.rejected.copy()
    state = duplicate.positions = copy(original.positions)
    state.past = state.past.copy()
    state.witness = state.witness.copy()
    state.columns = {}
    state.partitions = state.partitions.copy()
    return duplicate


def progress(stages, event, step, before, fresh, novel, prediction, settlement, target):
    current = dict(event=event, step=step, input=before, fresh=fresh, local_new=novel)
    if "generated" in settlement:
        stages.setdefault("generated", dict(**current, rule=settlement["generated"]))
    if "validated" in settlement:
        stages.setdefault("validated", dict(**current, rule=settlement["validated"]))
    if prediction.use:
        usage = dict(**current, seal=prediction.seal(), outcome=sha256(target).hexdigest(),
                     right=prediction.answer == target, gain=settlement["net"])
        stages.setdefault("used", usage)
        if novel and prediction.answer == target:
            stages.setdefault("local_success", usage)
            if fresh:
                stages.setdefault("new_success", usage)
                if settlement["net"] > 0:
                    stages.setdefault("new_gain", usage)


def audit_path(history, event, prediction):
    """将一次实际使用追回到同一命令、同一程序的训练和独立确认。"""
    check = prediction.validation
    require(prediction.use and prediction.dependencies and check < event, "invalid use")
    origins = {n: history[n] for n, _ in prediction.dependencies}
    require(all(n < event and row["generated"] == prediction.rule
                for n, row in origins.items()), "training crossed rule")
    receipt = history[check]
    require(receipt["validation"] == prediction.rule and receipt["novel"]
            and all(a["command"] == receipt["command"] == history[event]["command"]
                    for a in origins.values()), "validation crossed rule/command")
    prior = [n for n in origins if n < check]
    require(prior and all(origins[n]["input"] != receipt["input"] for n in prior),
            "missing prior training or validation input repeated")
    return dict(training=origins, confirmation=receipt)


def compare(counts, label, same_command, fresh, live, test, target):
    """相同前图与命令上比较完整答案，分开列出整个分支和局部来源的贡献。"""
    before, after = live.answer == target, test.answer == target
    for which in ("all", "same_command" if same_command else "different_command"):
        for novelty in ("aligned", "fresh" if fresh else "repeated"):
            slot = counts.setdefault("/".join((label, which, novelty)), Counter())
            slot.update(count=1, live=int(before), branch=int(after), added=int(after and not before),
                        lost=int(before and not after), identical=int(test.answer == live.answer),
                        used=int(test.use), local_added=int(after and test.ticket.answer != target),
                        local_lost=int(not after and test.ticket.answer == target))


def study(root, gate):
    index = root/"tests/bench/v22_relation_inputs.json"
    catalog = json.loads(index.read_bytes())
    seen, count, cases, traces = set(), Counter(), [], []
    comparisons = {}
    signed, settled = sha256(), sha256()
    for batch, game, name, lines in records(catalog, root, games(catalog)):
        active = reader = shadow = None
        history = {}
        for dispatch in lines:
            command = dispatch.command
            opening = command == RESET
            if not opening:
                count["dispatched"] += 1
                ticket = active.ask(command)
                key = ticket.before, command
                fresh = key not in seen
                seen.add(key)
                node = reader.active.get(command)
                backup = branch(reader, gate.factor) if node and node.validated else None
                live = reader.issue(ticket)
                alternatives = {}
                if live.use:
                    roots = tuple(root for root, _ in live.dependencies)
                    require(roots and live.validation < ticket.event, "invalid authorisation")
                    for label, drop in (("one", roots[:1]), ("last", roots[-1:]), ("all", roots),
                                        ("validation", (live.validation,))):
                        other = branch(backup, gate.factor)
                        for event in drop:
                            other.withdraw(event)
                        alternatives[label] = other.issue(ticket).seal()
                    require(not alternatives["all"]["use"] and not alternatives["validation"]["use"],
                            "unpaid authorization survived withdrawal")
                    if shadow is None:
                        shadow = backup
                        for event in roots:
                            shadow.withdraw(event)
                        # 冷启动对照只拿当前公开前图和未来实际发出的命令。
                        # 保持原命令，切断历史读数、生成器、来源支持和路线信用。
                        cold = Kernel(active.grid.shape, ticket.before, gate.factor, paired=True)
                        derived = SourceLearning(cold.grid, gate.factor)
                        trial = dict(batch=batch, game=game, file=name, removed=roots, cold={},
                                     anchor=ticket.event-1, prior=live.seal(),
                                     authorization=audit_path({**history, ticket.event: {"command": command}},
                                                              ticket.event, live),
                                     evidence={},
                                     removed_rule=live.rule, command=command, event=ticket.event,
                                     step=dispatch.step, stages={})
                        traces.append(trial)
                        branches = {"stages": history.copy(), "cold": {}}
                second = shadow.issue(ticket) if shadow else None
                restart = None
                if shadow:
                    issued = cold.ask(command)
                    require(issued.before == ticket.before and issued.event+trial["anchor"] == ticket.event,
                            "cold prefix drift")
                    restart = derived.issue(issued)
                    require(all(root >= 1 and min(inputs) >= 0 for root, inputs in restart.dependencies),
                            "history before new anchor")
                if second and ticket.event == trial["event"]:
                    require(second.seal() == alternatives["all"], "inconsistent fork")
                issue = dict(batch=batch, game=game, step=dispatch.step, event=ticket.event, cmd=command,
                             input=sha256(ticket.before).hexdigest(), live=live.seal(), withdraw=alternatives,
                             rebuilt=second.seal() if second else None, cold=restart.seal() if restart else None)
                signed.update(canonical(issue))
            reply = next(lines)
            if not opening:
                size = reply.width * reply.height
                windows = tuple(reply.pixels[i:i+size] for i in range(0, len(reply.pixels), size))
                target = reply.image if reply.aligned else None
                outcome = active.pay(ticket, target, windows=windows)
                original = reader.settle(live, target, outcome.get("novel", False))
                changed = shadow.settle(second, target, outcome.get("novel", False)) if shadow else None
                payment = None
                if shadow:
                    clean = cold.pay(issued, target, windows=windows)
                    payment = derived.settle(restart, target, clean.get("novel", False))
                settled.update(canonical((original, changed, payment)))
            if not reply.aligned:
                count["segments"] += 1
                cold = derived = None
                active = Kernel((reply.height, reply.width), reply.image, gate.factor, paired=True)
                reader, shadow, trial = SourceLearning(active.grid, gate.factor), None, None
                history = {}
                continue
            count["aligned"] += 1
            history[ticket.event] = dict(step=dispatch.step, input=issue["input"], command=command,
                                         novel=outcome["novel"], generated=original.get("generated"),
                                         validation=original.get("validated"))
            if fresh:
                count["fresh"] += 1
                count["combined"] += int(live.answer == target)
            if live.use:
                count["used"] += 1
                require(history[live.validation]["validation"] == live.rule, "different validator")
                require(all(history[root]["generated"] == live.rule for root in roots), "different rule")
                if len(roots) > 1:
                    count["several_proofs"] += 1
                    count["retained_one"] += int(alternatives["one"]["use"])
                    count["retained_last"] += int(alternatives["last"]["use"])
                if fresh:
                    count["fresh_uses"] += 1
                    count["right"] += int(live.answer == target)
                    count["gained"] += int(original["net"] > 0)
                    count["lost"] += int(original["net"] < 0)
                    if original["net"]:
                        origins = {root: history[root] for root in (*roots, live.validation)}
                        cases.append(dict(**issue, origins=origins, outcome=sha256(target).hexdigest(),
                                          net=original["net"]))
            if shadow:
                for label, dispatched, pred, paid, choice in (
                    ("stages", ticket, second, changed, outcome),
                    ("cold", issued, restart, payment, clean),
                ):
                    same = trial["command"] == command
                    compare(comparisons, label, same, fresh, live, pred, target)
                    branch_history = branches[label]
                    branch_history[dispatched.event] = dict(
                        step=dispatch.step, input=issue["input"], command=command, novel=choice["novel"],
                        generated=paid.get("generated"), validation=paid.get("validated"))
                    if pred.use:
                        path = audit_path(branch_history, dispatched.event, pred)
                        if same and choice["novel"] and fresh and paid["net"] > 0:
                            trial["evidence"].setdefault(label, dict(
                                **path, step=dispatch.step, live=live.seal(), live_correct=live.answer == target))
            if shadow and trial["command"] == command:
                progress(trial["stages"], ticket.event, dispatch.step, issue["input"], fresh,
                         outcome["novel"], second, changed, target)
                progress(trial["cold"], issued.event, dispatch.step, issue["input"], fresh,
                         clean["novel"], restart, payment, target)
    stages = Counter(stage for case in traces for stage in case["stages"])
    cold_stages = Counter(stage for case in traces for stage in case["cold"])
    return dict(index=sha256(index.read_bytes()).hexdigest(), commitments=signed.hexdigest(),
                payments=settled.hexdigest(), native=gate.report(), totals=count, cases=cases, forks=len(traces),
                stages=stages, cold_stages=cold_stages, traces=traces, comparisons=comparisons)


if __name__ == "__main__":
    with native(Path(sys.argv[1]).resolve()) as verifier:
        print(json.dumps(study(Path.cwd(), verifier), sort_keys=True))

"""在旧公开候选菜单上复算新提案和新轮次的准入，不发令、不入账。

python tests/bench/v22_experiment_admission.py records.jsonl.gz OUTPUT --sha256 DIGEST
输入由 v22_experiment_records.py 从原件导出。每个前缀从空反馈重新开始。
只在原服务轮次开始时单独插入一个新问题，固定原有续接和其余生产者。
原生执行发现和准入，独立解释器重算旧票和加票后的排序。未执行的指令没有回执。
"""
import argparse
from collections import Counter
import gzip
from hashlib import file_digest, sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[2]/p) for p in ("", "python/src", "scripts")]

import numpy as np
from scripts.v21_permutation_routes import replay
from scripts.v21_source_routes import supplier
from scripts.v22_generated_reads import original
from scripts.v22_operational import action, digest, legal, require
from scripts.v22_search_experiments import ExperimentReview, discover, measure, probe_for
from scripts.v22_step_recheck import historical_boundary
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tests.bench.v22_experiment_records import FORMAT
from tests.bench.v22_issued_circuit import wire_digest
from tests.bench.v22_observed_use import emit, packed

ROOT = Path(__file__).resolve().parents[2]


def raw_hash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def records(stream):
    chain = sha256()

    def take():
        raw = stream.readline()
        require(raw, "incomplete archive")
        chain.update(raw)
        return json.loads(raw)

    header = take()
    require(header["format"] == FORMAT and header["sessions"] > 0, "foreign archive")
    seen = set()
    for _ in range(header["sessions"]):
        meta = take()
        require(meta["kind"] == "start" and meta["count"] > 0 and meta["supervision"] not in seen,
                "repeated or empty public session")
        seen.add(meta["supervision"])
        previous = prior = None
        number = 0
        for _ in range(meta["count"]):
            row = take()
            event, view = row["event"], row.get("decision")
            require(row["kind"] == "receipt" and event["completion"] == "confirmed"
                    and event["before_ref"] == (previous and previous["event_id"])
                    and (event["sequence"] == previous["sequence"]+1 if previous else event["sequence"] in (1, 2))
                    and (view is not None) == bool(event["action"]["id"]), "broken public prefix")
            if view is not None:
                require(prior and view["round"] == number + int(view["ballot"] is not None)
                        and legal(action(event["action"]), np.asarray(prior["frame"][-1]), prior["available_actions"]),
                        "changed service round or illegal command")
                require(bool(view["route"]) == bool(view["reads"]), "partly removed generated route")
                number = view["round"]
            yield header, meta, prior, row
            previous, prior = event, row["data"]
    expected = chain.hexdigest()
    require(take() == dict(kind="end", digest=expected) and not stream.read(1), "altered public archive")


def ready(arb):
    """在确认的新轮次，只有在原保护条件下才会排除 operational 的票。"""
    offers = [p for p in arb["candidates"] if p["ready"]]
    protected = arb.get("history_continuations") or arb.get("branch_continuations") or any(
        p["control"] or p["source"] == "repeat_confirmation" for p in offers)
    return {p["question"] for p in offers if not (protected and p["source"] == "operational")}


def reduced(arb):
    """仅传给原生准入的公开事实，省去旧胜者、结果及与轮次无关的候选细节。"""
    if arb is None:
        return None
    context = {k: arb[k] for k in ("remaining_actions", "action_comparison_version", "history_starts",
                                   "history_continuations", "branch_continuations", "visual_continuations") if k in arb}
    context["candidates"] = []
    for p in arb["candidates"]:
        if not p["ready"]:
            continue
        require("metered_offer" not in p, "first metered encounter needs its own public service record")
        item = {k: p[k] for k in ("question", "source", "reason", "control")}
        if p["source"] == "relation" and p["reason"] == "test_context_transfer":
            item["review"] = p["subject"][-1].get("revision_review", False)
        if p.get("root_consequence"):
            item["guaranteed"] = p["root_consequence"].get("guaranteed")
        if p.get("generated_probe"):
            item["generated"] = p["generated_probe"]["fresh"]
        if p.get("operational_probe"):
            item["operational"] = p["operational_probe"]["priority"][0]
        motion = ((p.get("spatial_service") or {}).get("origin") or {}).get("motion_experiment")
        if motion:
            item["phase"] = motion["phase"]
        context["candidates"].append(dict(item, endpoint="endpoint_repetition" in p, common="common_probe" in p))
    return context


def add_offer(arb, before, choice):
    """复现 ActionAgenda 中 open_questions 的末尾插入点，所有其他票的次序保持不变。"""
    a, x, y = choice["command"]
    target = dict(unit="controlled_contrast", target=choice["problem"])
    probe = probe_for(before, choice)
    offer = dict(source="effect_discrimination", action=dict(id=a, x=x, y=y) if a == 6 else dict(id=a),
                 reason="test_search_experiment", question=probe["question"], subject=[choice["problem"]],
                 separation=0, control=False, contrast=True, unvisited=False, information=0.0, unit=target["unit"],
                 comparison_domain=target, comparison_scope=wire_digest(target), ready=True, search_probe=probe)
    old = arb["candidates"]
    require(all(p["question"] != probe["question"] and "search_probe" not in p for p in old), "duplicate binding")
    pos = next((i for i, p in enumerate(old) if p["source"] not in ("circuit", "effect_discrimination")
                or any(k in p for k in ("effect_probe", "generated_probe", "construction_probe"))), len(old))
    expanded = old[:pos]+[offer]+old[pos:]
    require([p for p in expanded if supplier(p) != "search_experiment"] == old, "changed old suppliers")
    return dict(arb, candidates=expanded), offer


def check_native(row, i, before, plan, question, original_ready):
    require(row and row["i"] == i and row["before"] == before and row["q"] == question and
            digest(row.get("discrimination")) == digest(plan.get("frontier", {}).get("discrimination")) and
            all(digest(row[k]) == digest(plan[k]) for k in ("status", "counts", "choice")),
            "changed prospective discovery")
    ballot = row["ballot"]
    require((ballot is not None) == (original_ready is not None), "shifted native service")
    if ballot is not None:
        expected = sorted(original_ready | {question}) if question else None
        require(ballot["old"] == sorted(original_ready) and ballot["new"] == expected, "changed native admission")


def can_compare(vote, choice, command):
    return bool(vote and choice and vote["ranked"] and vote["selected"] == choice["command"] == command)


def vote_on_prefix(arb, before, choice, original_command):
    if arb is None:
        return None
    saved = (arb.get("source_replay") or {}).get("actual")

    def rank(context):
        offers = [p for p in context["candidates"] if p["ready"]]
        return replay(context, offers, ready(context), False, "actual", observed=saved)

    old = rank(arb)
    require((saved is None or digest(old) == digest(saved))
            and old["eligible"] == sorted(arb["ranking_ready"])
            and old["choice"]["question"] == arb["choice"]["question"]
            and old["choice"]["action"] == arb["choice"]["action"] == original_command,
            "historical vote was not reproduced")
    result = dict(original=old["choice"], sealed=saved is not None, ranked=False)
    if choice is not None:
        expanded, proposed = add_offer(arb, before, choice)
        after = rank(expanded)
        selected = list(action(after["choice"]["action"]))
        result.update(ranked=proposed["question"] in after["eligible"], selected=selected,
                      changed=selected != list(action(original_command)),
                      changed_question=after["choice"]["question"] != old["choice"]["question"],
                      would_serve=proposed["question"] in after["eligible"] and selected == choice["command"])
    return result


def menu(view, prior):
    return [c for c in view["commands"] if c[0] in prior["available_actions"]]


def write_inputs(source, output):
    counts = Counter()
    for header, meta, prior, row in records(source):
        view = row.get("decision")
        if prior is None:
            observer = ExperimentReview("full", meta["supervision"])
        if view is None:
            counts["resets"] += 1
            continue
        counts["actions"] += 1
        if not view["route"] or not view["reads"]:
            counts["missing_route"] += 1
            observer.observe(row["event"], view, prior, row["data"])
            continue
        require(view["route"]["rebind"] != {"status": "withdrawn"}, "withdrawn source needs its withdrawal record")
        counts["prefixes"] += 1
        offer = view["route"]["offer"]
        if offer and offer["kind"] == "experiment":
            offer = dict(kind=offer["kind"], command=offer["command"], phase=offer["effect"]["phase"],
                         members=offer["effect"]["members"], answers=offer["trial"]["answers"])
        elif offer and offer["kind"] in ("prepare", "continue"):
            offer = dict(kind=offer["kind"], command=offer["command"], plan={
                k: v for k, v in offer["plan"].items() if k in ("holds", "protected", "wanted", "universal")})
        elif offer:
            offer = dict(kind=offer["kind"])
        event = row["event"]
        before = event["before_ref"]
        emit(output, dict(before=before, anchor=view["reads"][0], prior=packed(prior["frame"][-1]).hex(),
                          menu=prior["available_actions"], commands=menu(view, prior),
                          remaining=view["remaining"], offer=offer))
        emit(output, dict(before=before, round=reduced(view["ballot"])))
        observer.observe(event, view, prior, row["data"])
        emit(output, dict(before=before, event=event["event_id"], command=action(event["action"]),
                          group=observer.groups[event["event_id"]],
                          windows=[packed(image).hex() for image in row["data"]["frame"]]))
    require(counts["prefixes"], "no inspectable public calls")
    return dict(header, **counts)


def followup(fit, base, history, arb, event):
    """每次只放回一个旧同令观察，用相同的当前菜单与无保留对照比较。"""
    if not history:
        return []
    require(digest(fit(history, "no_retention")) == digest(base), "no-retention changed the control")
    results = []
    for problem, previous in history.items():
        candidates = []
        choice = fit({problem: previous}, "full", audit=candidates)["choice"]
        candidate = next((p for p in candidates if p["problem"] == problem), None)
        same = bool(choice and choice["problem"] == problem)
        status = choice["path"] if same else candidate["status"] if candidate else "absent"
        vote = vote_on_prefix(arb, event["before_ref"], choice, event["action"]) if same else None
        results.append(dict(problem=problem, origin=previous["event"], status=status,
                            restricted=previous["retired"] is not None,
                            changed_offer=same and choice["command"] != base["choice"]["command"],
                            changed_read=same and choice["values"][0] != choice["fallback"],
                            vote=vote, proposal=choice if same else None))
    return results


def comparison(vote, choice, ids, groups, event, boundary, data):
    cmd = list(action(event["action"]))
    if not can_compare(vote, choice, cmd):
        return None
    require(event["event_id"] not in ids and ids[-1] == event["before_ref"]
            and set(choice["sources"]) <= set(ids), "unbound conditional measurement")
    question = probe_for(event["before_ref"], choice)["question"]
    context = dict(choice=choice, reads=ids, origins=[groups.get(s) for s in choice["sources"]],
                   selected=cmd, question=question, before=event["before_ref"], seal=None, served=True)
    result = measure(context, event["event_id"], boundary, data, groups)
    return {k: result[k] for k in ("status", "boundary", "separation", "errors", "reference", "net",
                                    "retained", "withdrawn", "feedback")}


def inspect(source, native, output, *, extensions=False, discrimination=False):
    """先独立核对前缀和原选票；仅同令观察允许在后面读取结果。"""
    counts = Counter()
    history, samples = {}, []
    index = 0
    for _, meta, prior, row in records(source):
        event, data = row["event"], row["data"]
        view = row.get("decision")
        if prior is None:
            observer = ExperimentReview("full", meta["supervision"])
        if view is None or not view["route"] or not view["reads"]:
            samples.clear()
            history.clear()
            if view is not None:
                observer.observe(event, view, prior, data)
            continue
        index += 1
        before, received = event["before_ref"], event["event_id"]
        ids = view["reads"]
        if ids[0] == before:
            samples.clear()
            history.clear()
        require(ids == [samples[0].before if samples else before] + [s.event for s in samples]
                and ids[-1] == before and received not in ids, "non-contiguous experiment inputs")
        image = np.asarray(prior["frame"][-1], dtype=np.uint8)
        commands = menu(view, prior)

        def fit(memory, mode, *, audit=None):
            from scripts.v22_search_reach import Scope
            return discover(samples, image, commands, memory, mode, view["remaining"], view["route"]["offer"],
                            audit=audit, pending={}, scope=Scope((), observer.groups if discrimination else {},
                                                                {} if extensions else None),
                            discrimination=discrimination)

        current = fit({}, "full")
        choice = current["choice"]
        question = probe_for(before, choice)["question"] if choice else None
        arb = view["ballot"]
        actual = next(native, None)
        require(actual and actual["reads"] == ids, "changed or missing native inputs")
        check_native(actual, index, before, current, question, ready(arb) if arb else None)
        vote = vote_on_prefix(arb, before, choice, event["action"])
        probes = followup(fit, current, history, arb, event)
        counts["rounds"] += int(vote is not None)
        counts["sealed_votes"] += int(bool(vote and vote["sealed"]))
        counts["proposals"] += int(choice is not None)
        if vote and choice:
            counts["fresh_"+choice["trigger"]] += 1
            counts["ranked"] += int(vote["ranked"])
            counts["would_change"] += int(vote["changed"])
            counts["would_change_and_serve"] += int(vote["changed"] and vote["would_serve"])

        # 没有新发令。只比较旧命令和新提案完全重合且获准排序的观察。
        cmd = list(action(event["action"]))
        observer.observe(event, view, prior, data)
        boundary = historical_boundary(prior, data, cmd[0])
        for probe in probes:
            counts["followup_"+probe["status"]] += 1
            counts["changed_offer"] += int(probe["changed_offer"])
            counts["changed_read"] += int(probe["changed_read"])
            trial = comparison(probe["vote"], probe["proposal"], ids, observer.groups, event, boundary, data)
            probe["same_command"] = trial
            if trial is not None:
                counts["followup_same_command"] += 1
                if trial["feedback"] is not None:
                    counts["followup_separate"] += 1
                    counts["followup_increment"] += trial["feedback"]
        evidence = comparison(vote, choice, ids, observer.groups, event, boundary, data)
        if evidence is not None:
            counts["same_command"] += 1
            counts["observed_"+(evidence["separation"] or evidence["boundary"])] += 1
            if evidence["status"] in ("supported", "refuted"):
                port = evidence["retained"]
                history[choice["problem"]] = dict(event=received, binding=choice["binding"], port=port,
                                                  status="retained" if port is not None else "restricted",
                                                  retired=evidence["withdrawn"])
                counts["observed_"+evidence["status"]] += 1
        emit(output, dict(game=meta["game"], event=received, before=before, decision=row["decision_hash"],
                          receipt=row["event_hash"], status=current["status"], question=question, vote=vote,
                          same_command=evidence, conditional_followup=probes))
        windows = [np.asarray(f, dtype=np.uint8).ravel() for f in data["frame"]]
        samples.append(original(event, cmd, image.ravel(), windows))
    require(next(native, None) is None, "extra native experiment")
    return dict(counts, inspected=index, issued=0, causal_credit=False)


def main(source, output, expected):
    require(raw_hash(source) == expected, "changed public export")
    output.mkdir(parents=True, exist_ok=False)
    inputs, native = output/"inputs.jsonl", output/"native.jsonl"
    with gzip.open(source, "rb") as records_file, inputs.open("x") as frames:
        evidence = write_inputs(records_file, frames)
    scripts = (Path(__file__), Path(__file__).with_suffix(".jl"), Path(__file__).with_name("v22_experiment_records.py"))
    provenance = dict(source=expected, inputs=raw_hash(inputs), scripts={p.name: raw_hash(p) for p in scripts},
                      implementation=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT, runtime, "-O0", "--compiled-modules=existing", str(scripts[1].resolve()),
                            str(inputs.resolve()), str(native.resolve()), digest(provenance))
    started = perf_counter_ns()
    with (output/"native.log").open("xb") as log:
        subprocess.run(command, cwd=ROOT, env=julia_environment(runtime), stdout=log, stderr=log, check=True)
    elapsed = perf_counter_ns()-started
    checked = output/"checked.jsonl"
    with gzip.open(source, "rb") as records_file, native.open() as issues, checked.open("x") as report:
        from scripts.v22_step_contract import extensions_supplied, discrimination_supplied
        commit = provenance["implementation"]
        results = inspect(records_file, map(json.loads, issues), report, extensions=extensions_supplied(commit),
                          discrimination=discrimination_supplied(commit))
    require(results["inspected"] == evidence["prefixes"] and raw_hash(source) == expected
            and raw_hash(inputs) == provenance["inputs"], "source changed during replay")
    summary = dict(provenance=provenance, evidence=evidence, results=results,
                   native_ns=elapsed, native=raw_hash(native), checked=raw_hash(checked))
    with (output/"summary.json").open("x") as out:
        emit(out, summary)
    print(json.dumps(results, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    main(args.source, args.output, args.sha256)

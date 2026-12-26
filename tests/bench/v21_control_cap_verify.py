"""Refuse SDK replay until the sealed questions and a direct finite reconstruction agree."""

from collections import Counter
from contextlib import ExitStack
from pathlib import Path
import argparse
import csv
import gzip
import resource
import time

import numpy as np

from tests.bench import v21_control_cap_checks as finite
from tests.bench import v21_control_cap_freeze as signer
from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_control_cap_pixels as pixels
from tests.bench.v21_path_records import interpret
from tests.bench.v21_unseen_protocol import digest, require, save


ARMS = ("exact", "pooled")


def files():
    here = Path(__file__).resolve().parent
    local = [here/("v21_control_cap_"+p+".py") for p in ("verify", "pixels", "checks")]
    shared = Path(interpret.__code__.co_filename)
    code = [*local, shared, shared.with_name("v21_ordered_audit.py"),
            shared.parents[2]/"scripts/v21_ordered.py"]
    return {p.name: digest(p) for p in code}


def signed(folder):
    stamp = inputs.read(folder/"sealed.json")
    require(stamp["registered"] == digest(folder/"registered.json") and
            stamp["signatures"] == {name: digest(folder/name) for name in signer.ARTIFACTS},
            "broken pre-execution seal")
    return inputs.read(folder/"registered.json"), stamp


def tables(stack, folder):
    sheets = {}
    for label in ("frozen", "paths"):
        stream = stack.enter_context(gzip.open(folder/(label+".tsv.gz"), "rt"))
        sheets[label] = csv.DictReader(stream, delimiter="\t")
    return sheets


def as_frames(event):
    return list(np.frombuffer(event.pixels, dtype=np.uint8).reshape(-1, event.height, event.width))


def check_rows(sheets, branch, ops, meta, archive, epoch, counts):
    head = next(sheets["frozen"])
    current = meta["index"]
    witness = {}
    for k in range(epoch, current+1):
        entry, response = archive[k]
        witness[str(entry["step"])] = entry["command"], as_frames(archive[k-1][1])[-1], as_frames(response)
    prior = as_frames(archive[current][1])[-1]
    step = meta["step"]+1
    command_fields = ("capture", "step", "action", "column", "row")
    for depth, claim in enumerate(branch["forecasts"], 1):
        item = next(sheets["paths"])
        counts["path_rows"] += 1
        command = claim["command"]
        key = branch["keys"][depth-1]
        target = [branch["id"], str(step), *map(str, command)]
        require([item[f] for f in command_fields] == target and int(item["depth"]) == depth, "wrong branch")
        if depth == 1:
            require([head[f] for f in command_fields] == target and head["generated"] == item["net"],
                    "wrong first-step projection")
        receipt_ids = [str(archive[t][0]["step"]) for t in ops[key-1]["sources"]]
        require(item["sources"].split(",") == receipt_ids and not item["counterexamples"],
                "wrong phase evidence")
        expected = interpret(item, prior, witness, step, tuple(command), depth)
        known = claim["side"] != "unknown"
        single = set(ops[key-1]["windows"]) == {1}
        end = "complete" if depth == 5 else "tail"
        reason = "no_prestate" if not known else end if depth == len(branch["forecasts"]) else "continue"
        require((item["after"] == claim["image"] if known else expected.endpoint is None) and
                expected.count == (1 if single else None) and bool(expected.frames) == (single and known)
                and item["next"] == reason, "changed endpoint scope")
        if not known:
            break
        prior = expected.endpoint


def notes_for(item, seen):
    n = item["index"]
    if not item["consecutive"]:
        seen.clear()
    notes = []
    for arm in ARMS:
        model = item["views"][arm]
        for rank, query in enumerate(model.get("goals", []), 1):
            if query["reason"] != "ready":
                continue
            before = set(query["start"])
            opcodes = [[op["command"], op["move"], len(op["raw"]), op["alternatives"], op["blocks"]]
                       for op in model["operations"]]
            signature = inputs.stamp([item["menu"], model["members"], opcodes, model["residual"]["mode"],
                                      query["color"], query["refs"], query["relations"],
                                      query["targets"], [t for t in query["targets"] if t in before]])
            first = seen.setdefault((signature, arm), n)
            notes.append(dict(arm=arm, rank=rank, signature=signature, first=first))
    return notes


def review_question(meta, item, note, archive, reqs, problem, diagrams, sheets, counts, config):
    n, rank, arm = meta["index"], note["rank"], note["arm"]
    label = f"{item['series']}.{n}.{arm}.{rank}"
    require(problem["id"] == label and problem["index"] == n and problem["series"] == item["series"]
            and problem["prefix"] == meta["prefix"] and all(problem[k] == v for k, v in note.items()),
            "wrong opportunity")
    view = item["views"][arm]
    query = view["goals"][rank-1]
    require(problem["status"] == "computed" and problem["states"] <= config["limit"],
            "budget overflow cannot enter physical review")
    requests = reqs[arm]
    total = 1
    for key, req in zip(problem["support"]["bindings"], requests, strict=True):
        total *= diagrams.binding(key, req)
    require(total == int(problem["support"]["alternatives"]), "wrong support")
    g = finite.reconstruct(view, query)
    require(len(g["states"]) == problem["states"], "incomplete state space")
    cap = diagrams.graph(problem["diagram"], g)
    finite.check_policy(g, query, problem, cap)
    ans = problem["answer"]
    counts["reachable" if ans["distance"] >= 0 else "blocked"] += 1
    counts["satisfied"] += ans["distance"] == 0
    counts["questions"] += 1
    for num, branch in enumerate(problem["branches"], 1):
        require(branch["id"] == label+"."+str(num), "wrong branch key")
        vectors = pixels.forecast(view, archive[n][1], branch)
        finite.trajectory(diagrams, view, requests, query, problem, branch, vectors, config["alternatives"])
        check_rows(sheets, branch, view["operations"], meta, archive, item["epoch"], diagrams.counts)
        counts["branches"] += 1
        counts["unresolved_final"] += bool(int(branch["final"]["pending"]))
        counts["predicted_commands"] += len(branch["keys"])
    return label


def verify_series(tape, group, sheets, opportunities, proposals, diagrams, config):
    archive, changes, seen = {}, {}, {}
    counts = Counter()
    epoch = 0
    roots = []
    for meta, event in inputs.tape(tape):
        item = next(opportunities)
        n = meta["index"]
        archive[n] = meta, event
        if not meta["consecutive"]:
            epoch = n+1
        else:
            changes[n] = pixels.delta(archive[n-1][1], event)
        require(item["series"] == group and item["epoch"] == epoch and
                all(item[k] == v for k, v in meta.items()) and item["views"]["index"] == n and
                item["views"]["observations"] == n+1-epoch, "wrong history boundary")
        checks = {}
        for arm in ARMS:
            value = item["views"][arm]
            status = value["status"]
            require((status == "boundary") == (not meta["consecutive"]), "unmarked boundary")
            if status == "model":
                checks[arm] = pixels.check_model(value, archive, epoch, n, changes)
                if arm == "exact":
                    require(all(not op["button"] for op in value["operations"]), "mixed exact support")
            counts[arm+"_"+status] += 1
            counts[arm+"_questions"] += len(value.get("goals", []))
        notes = notes_for(item, seen)
        require(notes == item["notes"], "changed opening rule")
        expected = []
        if any(row["first"] == n for row in notes):
            counts["cuts"] += 1
            chosen = {}
            for row in notes:
                problem = next(proposals)
                label = review_question(meta, item, row, archive, checks, problem, diagrams, sheets, counts, config)
                expected.append(label)
                for branch in problem["branches"]:
                    sequence = tuple(tuple(r["command"]) for r in branch["forecasts"])
                    chosen.setdefault(sequence, []).append(branch["id"])
            roots.append((n, chosen))
        require(expected == item["ids"], "missing signed questions")
        counts["receipts"] += 1
        counts["commands"] += meta["command"][0] != 0
    # The historical next dispatch enters only the intervention comparator,
    # after independent verification of this entire sealed series.
    jobs = []
    for n, chosen in roots:
        meta = archive[n][0]
        original = archive[n+1][0]["command"] if n+1 in archive else None
        # In addition to a one-command contrast, match the nominal action
        # budget of every path. Derive only the already recorded commands.
        # Later replies never shorten an incumbent path to its advantage.
        skipped = []
        for width in sorted({1, *map(len, chosen)}):
            commands = []
            for step in range(n+1, n+width+1):
                if step not in archive:
                    skipped.append(dict(length=width, step=step, reason="tail"))
                    break
                cmd = archive[step][0]["command"]
                if cmd[0] not in meta["menu"] or not 1 <= cmd[0] <= 6:
                    skipped.append(dict(length=width, step=step, reason="menu_or_boundary"))
                    break
                commands.append(tuple(cmd))
            else:
                chosen.setdefault(tuple(commands), []).append("historical."+str(width))
        for number, (seq, refs) in enumerate(sorted(chosen.items()), 1):
            require(seq and all(1 <= key <= 6 and key in meta["menu"] for key, _, _ in seq),
                    "inadmissible intervention")
            jobs.append(dict(id=f"{group}.{n}.{number}", series=group, index=n, prefix=meta["prefix"],
                             labels=refs, commands=list(map(list, seq)), historical=original, skipped=skipped))
    return counts, jobs


def run(args):
    t0 = time.perf_counter_ns()
    args.output.mkdir(parents=True)
    args.workspace.mkdir(parents=True)
    source, signature = signed(args.signed)
    history, origin = inputs.histories(args.project, args.evidence, source["origin"]["game"], args.workspace)
    require(source["origin"] == origin and source["schema"] == signer.SCHEMA and
            source["code"] == signer.sources(args), "different issuer or input bytes")
    require(source["series"] == list(inputs.SERIES) and source["selection"] == "first-change-or-paired",
            "SDK preflight requires the entire registered panel")
    diagrams = finite.Diagrams(args.signed, args.project, args.gap)
    reads = inputs.records(args.signed/"opportunities.jsonl.gz")
    control = inputs.records(args.signed/"control.jsonl.gz")
    agenda = []
    with ExitStack() as stack:
        sheets = tables(stack, args.signed)
        for group, path in history.items():
            cost, jobs = verify_series(path, group, sheets, reads, control, diagrams, source)
            require(cost == Counter(signature["counts"][group]), "different coverage")
            agenda.extend(jobs)
            print(group, "verified", cost["questions"], "scheduled", len(jobs), flush=True)
        require(all(next(it, None) is None for it in [reads, control, *sheets.values()]), "trailing commitments")
    require(set(diagrams.lookup) == diagrams.already, "unreachable native transcript")
    payload = args.output/"agenda.jsonl.gz"
    with inputs.writer(payload) as write:
        for job in agenda:
            write(job)
    again, confirm = signed(args.signed)
    require(source == again and signature == confirm, "commitments changed during review")
    ok = dict(schema=signer.SCHEMA, seal=digest(args.signed/"sealed.json"), agenda=digest(payload),
              code=files(), counts=dict(diagrams.counts), sessions=len(agenda),
              prefix_commands=sum(row["index"] for row in agenda),
              branches=sum(len(row["commands"]) for row in agenda),
              claims=sum(len(row["labels"]) for row in agenda))
    save(args.output/"verified.json", ok)
    save(args.output/"costs.json", dict(elapsed_ns=time.perf_counter_ns()-t0,
                                     peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                     certificate=digest(args.output/"verified.json")))
    print(digest(args.output/"verified.json"), ok, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "source", "evidence", "signed", "workspace", "output"):
        parser.add_argument(field, type=Path)
    for field in ("julia", "gap"):
        parser.add_argument("--"+field, type=Path, required=True)
    run(parser.parse_args())

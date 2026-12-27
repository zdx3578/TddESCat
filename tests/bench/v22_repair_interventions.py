"""Pair unissued, nonempty repair predictions with actual public command branches.

These are experiments on prior prefixes. Never publish a grant or a solver
control claim from this comparison. The original phase replay is independently
reconstructed before the list of both arms is frozen.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from time import time_ns

from scripts.v21_collect import plan, save
from scripts.v22_forks import CONFIG, SERVER, capture_arm, digest, file_digest, official, read_arm, timeline
from tests.bench.v21_effect_invention import review
from tests.bench.v21_quotient_live import verify_bundle
from tests.bench.v21_unseen_protocol import canonical, require


def sealed_decision(public, entry):
    record = (public / "decisions" / (entry["command"] + ".json")).read_bytes()
    require(entry["decision"] and sha256(record).hexdigest() == entry["decision"], "Changed dispatch decision")
    return json.loads(record)


def reissued_overlap(before, item, decision, uses):
    """Compare the phase-only ablation with the same actual endpoint, once per write."""
    ticket = decision["effect_invention"]
    adjacent = decision["adjacent_effect"]
    forecast = adjacent["forecast"]
    require(tuple(ticket["command"]) == tuple(forecast["command"]) == item["action"]
            and adjacent["before"] == before["event"], "Crossed prediction scopes")
    frames = item["response"]["frame"]
    baseline = {tuple(row[1:]) for row in forecast["edits"] if row[0] == 0}
    full = before["response"]["frame"][-1]
    earlier, last, sources = set(), set(), {}
    for definition, use in uses:
        require(use["event"] == item["event"] and use["before"] == before["event"] and use["independent"],
                "Wrong later use")
        key = use["use"]
        require(sources.setdefault(key, (definition, use)) == (definition, use), "Different repair consumer")
        phase = use["phase"]
        index = len(frames)-1 if phase is None else phase
        require(0 <= index < len(frames), "Missing realized phase")
        actual = frames[index]
        for x, y, old, new in use["unique_phase_writes"]:
            require(0 <= y < len(full) and y < len(actual) and 0 <= x < len(full[y]) and x < len(actual[y])
                    and full[y][x] == old and actual[y][x] == new and old != new, "Different repair endpoint")
            if index == len(frames)-1:
                last.add((x, y, old, new))
            else:
                earlier.add((index, x, y, old, new))
    return dict(step=item["step"], event=item["event"], before=before["event"], decision=item["decision"],
                participation=ticket["participation"], command=list(item["action"]),
                consumers=[dict(use=k, definition=d) for k, (d, _) in sorted(sources.items())],
                intermediate=sorted(earlier), endpoint=sorted(last),
                already_predicted=sorted(last & baseline), outside_adjacent=sorted(last-baseline))


def live_overlap(public, history, lineage):
    require(not lineage["fixed_replay"], "A fixed replay is not a dispatch")
    uses = defaultdict(list)
    for link in lineage["links"]:
        for row in link["reuses"]:
            if row["independent"] and row["emitted"]:
                uses[row["event"]].append((link["child"]["definition"], row))
    rows = []
    for before, item in zip(history, history[1:]):
        found = uses.pop(item["event"], [])
        if found:
            rows.append(reissued_overlap(before, item, sealed_decision(public, item), found))
    require(not uses and len(rows) == lineage["independent_events"], "Missing live reissue")
    return dict(rows=rows, unique_phase_writes=lineage["unique_phase_writes"],
                already_predicted=sum(len(row["already_predicted"]) for row in rows),
                outside_adjacent=sum(len(row["outside_adjacent"]) for row in rows))


def live_rows(public, history):
    """Check the original dispatch commitment before opening each candidate menu."""
    for entry in history:
        if not entry["action"][0]:
            continue
        ticket = sealed_decision(public, entry)["effect_invention"]
        yield dict(decision=ticket)


def admitted_program(program, response, part, qualification):
    """Only the complete admitted contribution in the sealed composition is eligible."""
    require(part["admission"] == qualification["grant"]["id"], "Unrelated repair permission")
    writes = {tuple(w) for relation in response["relations"] if relation["phase"] == part["phase"]
              for w in relation["writes"]}
    targets = {(x, y, part["old"], part["value"]) for x, y, _ in part["cells"]}
    if not targets <= writes:
        return None
    return dict(program, qualification=qualification)


def schedule(history, rows, links, *, admitted=False):
    """Choose using only births and the menu available before the respective dispatch."""
    activations = defaultdict(set)
    admissions = defaultdict(dict)
    for link in links:
        child = link["child"]
        definition = child["definition"]
        activations[child["event"]].add(definition)
        if admitted and "validation" in link:
            receipt = link["validation"]
            grant = receipt["grant"]
            require(grant["definition"] == definition and grant["event"] == receipt["event"]
                    and grant["event"] != child["event"] and receipt["use"], "Foreign admission source")
            existing = admissions[receipt["event"]].setdefault(definition, receipt)
            require(existing == receipt, "Contradictory repair qualification")
    prior = None
    active = set()
    qualified = {}
    remaining = iter(rows)
    for index, item in enumerate(history):
        if not item["action"][0]:
            active.clear()
            qualified.clear()
        else:
            row = next(remaining)
            ticket = row["decision"]
            menu = ticket["menu"]
            require(tuple(ticket["command"]) == item["action"], "Different fixed command")
            for call in menu["calls"]:
                cmd = tuple(call["command"])
                if cmd == item["action"] or not menu["experiment"] or list(cmd) not in menu["commands"]:
                    continue
                response = call["response"]
                require(response["scope"]["before"] == prior["event"] and cmd[0] in menu["legal"],
                        "Unbound intervention command")
                programs = []
                for part in response["trace"]["parts"]:
                    definition = part["definition"]
                    if (definition not in active or (part["admission"] is not None) != admitted or not part["cells"]
                            or part.get("release", {}).get("fit", {}).get("status") == "blocked"):
                        continue
                    program = {k: part[k] for k in ("definition", "phase", "old", "value", "cells")}
                    if admitted:
                        if definition not in qualified:
                            continue
                        program = admitted_program(program, response, part, qualified[definition])
                        if program is None:
                            continue
                    programs.append(program)
                if programs:
                    yield dict(index=index, step=item["step"], prefix=item["prefix"], before=prior["event"],
                               issued=list(item["action"]), probe=list(cmd), response_seal=response["seal"],
                               proposed=call["proposed"], programs=programs)
        # The current reply cannot qualify its own command. Interruption
        # also clears the eligible child set before any new admission.
        for definition, receipt in admissions[item["event"]].items():
            require(definition in active and definition not in qualified, "Out-of-order repair grant")
            qualified[definition] = receipt
        active.update(activations[item["event"]])
        prior = item
    require(next(remaining, None) is None, "Missing intervention receipt")


def score(frame, reply, program):
    idx = program["phase"]["index"]
    if idx is not None and idx >= len(reply["frame"]):
        return dict(status="missing_phase")
    actual = reply["frame"][-1 if idx is None else idx]
    if list(map(len, frame)) != list(map(len, actual)):
        return dict(status="unaligned")
    cells = program["cells"]
    pixels = {(x, y) for x, y, _ in cells}
    require(pixels and len(pixels) == len(cells) and all(0 <= y < len(frame) and 0 <= x < len(frame[y])
            and frame[y][x] == program["old"] for x, y in pixels), "Wrong repair input")
    errors = [[x, y, actual[y][x]] for x, y in sorted(pixels) if actual[y][x] != program["value"]]
    return dict(status="miss" if errors else "hit", targets=len(pixels), wrong=errors)


def comparison(history, item, replies):
    issued, probe = replies["issued"], replies["probe"]
    if issued is None or probe is None or issued != history[item["index"]]["response"]:
        return dict(status="incomparable")
    frame = history[item["index"]-1]["response"]["frame"][-1]
    rows = []
    for program in item["programs"]:
        scores = {arm: score(frame, reply, program) for arm, reply in replies.items()}
        outcome = {("hit", "miss"): "probe_only", ("miss", "hit"): "issued_only",
                   ("hit", "hit"): "both", ("miss", "miss"): "neither"}.get(
                       (scores["probe"]["status"], scores["issued"]["status"]), "incomparable")
        rows.append(dict(definition=program["definition"], scores=scores, outcome=outcome))
    return dict(status="compared", outcomes=rows)


def collect(bundle, out, scheduled, history, seal):
    with ExitStack() as stack:
        services = {}
        for name in ("issued", "probe"):
            root = out/name
            root.mkdir()
            services[name] = stack.enter_context(official(bundle, root))
        for n, item in enumerate(scheduled["items"]):
            for name, base in services.items():
                require(file_digest(out/"scheduled.json") == seal, "Changed intervention plan")
                capture_arm(base, scheduled["game"], history[:item["index"]], tuple(item[name]),
                            out/name/(str(n)+".jsonl.gz"), seal)

def inspect(out, scheduled, history, seal):
    counters = Counter()
    results = []
    guids = set()
    for n, item in enumerate(scheduled["items"]):
        evidence, replies = {}, {}
        for name in ("issued", "probe"):
            info, reply = read_arm(scheduled["game"], history[:item["index"]], tuple(item[name]),
                                   out/name/(str(n)+".jsonl.gz"), seal)
            require(info["guid"] and info["guid"] not in guids, "Reused official attempt")
            guids.add(info["guid"])
            evidence[name] = info
            replies[name] = reply if info["status"] == "aligned" else None
            counters["verified_prefix_receipts"] += info["verified"]
            counters["arms"] += 1
        result = comparison(history, item, replies)
        counters[result["status"]] += 1
        for row in result.get("outcomes", ()):
            counters[row["outcome"]] += 1
        results.append(dict(index=n, evidence=evidence, **result))
    return dict(game=scheduled["game"], seal=seal, counts=dict(counters), results=results)


def observations(history, scheduled, result):
    """Return whole-group results for the controller's exact, frozen use only."""
    require(len(result["results"]) == len(scheduled["items"]), "Missing paired observation")
    for number, (item, pair) in enumerate(zip(scheduled["items"], result["results"], strict=True)):
        require(pair["index"] == number, "Switched pair")
        if pair["status"] != "compared":
            continue
        rows = pair["outcomes"]
        parts = item["programs"]
        require(rows and [p["definition"] for p in parts] == [r["definition"] for r in rows]
                and len(rows) == len({p["definition"] for p in parts}), "Different repair audience")
        # Never infer a missing phase, a hold, or another program's success.
        if any(row["outcome"] == "incomparable" for row in rows):
            continue
        origin = history[item["index"] - 1]
        require(origin["event"] == item["before"], "Mismatched intervention prefix")
        before = origin["response"]["frame"][-1]
        complete = {label: all(row["scores"][label]["status"] == "hit" for row in rows)
                    for label in ("issued", "probe")}
        yield dict(prefix=item["prefix"], step=item["step"], before=item["before"],
                   frame=before, frame_digest=digest(before), issued=item["issued"], probe=item["probe"],
                   programs=parts, complete=complete,
                   arms={k: a["receipt"] for k, a in pair["evidence"].items()})


def export_observations(path, history, scheduled, result):
    rows = list(observations(history, scheduled, result))
    require(not path.exists() and rows, "Select a new path and comparable inputs")
    outcomes = Counter((r["complete"]["probe"], r["complete"]["issued"]) for r in rows)
    with path.open("x", encoding="utf8") as stream:
        json.dump(dict(seal=result["seal"], game=scheduled["game"], rows=rows), stream, allow_nan=False)
        stream.write("\n")
    return dict(comparable=len(rows), frames=len({r["frame_digest"] for r in rows}),
                probe_only=outcomes[True, False], issued_only=outcomes[False, True],
                both=outcomes[True, True], neither=outcomes[False, False])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("replay", type=Path, nargs="?")
    parser.add_argument("--admitted", action="store_true", help="check unissued calls after actual live admission")
    parser.add_argument("index", type=int, nargs="?", help="zero-based trajectory index in the fixed-command replay")
    parser.add_argument("out", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--export", type=Path, help="write verified pre-action frames and group labels")
    parser.add_argument("--collect", action="store_true", help="issue paired official actions in a fresh directory")
    args = parser.parse_args()
    games, default = plan()
    bundle = args.bundle or default
    verify_bundle(bundle, games)
    if args.admitted:
        require(args.replay is None and args.index is None, "An admission needs the original live decision")
        image = None
    else:
        require(args.replay and args.index is not None and args.index >= 0, "Invalid trajectory")
        image = json.loads(args.replay.read_bytes())[args.index]
    report = review(args.public, image)
    game = report["game"]
    history = timeline(args.public, game)
    if args.admitted:
        rows = live_rows(args.public, history)
        source = dict(live_admissions=True, decisions=digest([r["decision"] for r in history]))
    else:
        rows = image["rows"]
        source = dict(replay=file_digest(args.replay), trajectory=args.index)
    items = list(schedule(history, rows, report["phase_lineage"]["links"], admitted=args.admitted))
    require(items, "No unissued nonempty repair opportunities")
    scheduled = dict(game=game, **source, items=items,
                     manifest=file_digest(bundle/"offline_public_games_manifest.json"),
                     server=file_digest(SERVER), config=file_digest(CONFIG))
    out = args.out
    contract = out/"scheduled.json"
    if args.collect:
        require(not out.resolve().is_relative_to(args.public.resolve()) and
                not out.resolve().is_relative_to(bundle.resolve()), "Evidence must remain separate")
        out.mkdir(exist_ok=False, parents=True)
        save(contract, scheduled)
        seal = file_digest(contract)
        save(out/"start.json", dict(seal=seal, time_ns=time_ns(), pairs=len(items)))
        collect(bundle, out, scheduled, history, seal)
    require(canonical(json.loads(contract.read_bytes())) == canonical(scheduled), "Different intervention sources")
    seal = file_digest(contract)
    require(json.loads((out/"start.json").read_bytes())["seal"] == seal, "Unsigned intervention inputs")
    result = inspect(out, scheduled, history, seal)
    if args.collect:
        save(out/"summary.json", result)
    else:
        require(canonical(json.loads((out/"summary.json").read_bytes())) == canonical(result),
                "Intervention summary differs from raw arms")
    if args.admitted:
        print(json.dumps(live_overlap(args.public, history, report["phase_lineage"]), sort_keys=True))
    if args.export:
        require(not args.export.resolve().is_relative_to(args.public.resolve()) and
                not args.export.resolve().is_relative_to(bundle.resolve()), "Keep labels outside public inputs")
        print(json.dumps(export_observations(args.export, history, scheduled, result), sort_keys=True))
    print(json.dumps(dict(game=game, pairs=len(items), seal=seal, counts=result["counts"]), sort_keys=True))


if __name__ == "__main__":
    main()

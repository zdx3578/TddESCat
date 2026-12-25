"""Read a closed SDK ledger. The optional prior archive is compared only after that audit."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import time

if __package__:
    from . import v21_inverse_review as basis
    from .v21_inverse_review_hold import interventions
    from .v21_inverse_review_production import compare_production
else:
    import v21_inverse_review as basis
    from v21_inverse_review_hold import interventions
    from v21_inverse_review_production import compare_production

digest, encode, require = basis.digest, basis.encode, basis.require


def read(path):
    return json.loads(path.read_bytes())


def prefix_history(path, end):
    result = []
    with gzip.open(path) as stream:
        for row in map(json.loads, stream):
            if row["kind"] == "dispatch":
                command = row["value"]["action"]
            if row["kind"] == "receipt":
                require(row["number"] == len(result), "unordered origin")
                header = row["value"]
                frames = header.pop("frame")
                result.append((command if result else [0, -1, -1], header, frames))
                if row["number"] == end:
                    return result
    raise ValueError("incomplete history")


def checked_models(seal_dir, plan, stages):
    """Recreate every plan. Check the native transcripts against the recorded layers."""
    expected = {"arrivals": [], "held": []}
    for name in ("initial", "joint"):
        record = plan["studies"][name]
        graph, cap = record["graph"], record["cap"]
        require(graph == basis.model(stages[name], 10000) == basis.model(stages[name+"_rebound"], 10000),
                "operator differs from sealed map")
        for key in ("input", "output"):
            path = seal_dir/name/(key+".txt")
            require(digest(path) == cap[key+"_sha256"], "GAP transcript mismatch")
        require((seal_dir/name/"input.txt").read_bytes() == basis.wire(graph), "wrong finite domain input")
        versions, joint, layers, proof = basis.projections(graph, (seal_dir/name/"output.txt").read_text())
        require(joint == cap["joint"] and layers == cap["layers"] and proof == cap["projection"]
                and dict(zip(basis.PACKAGES, versions, strict=True)) == cap["versions"],
                "altered native result")
        stats = basis.check_distances(graph, cap)
        require(all(plan["reports"][name]["layers"][k] == v for k, v in stats.items() if k != "elapsed_ns"),
                "inconsistent independent search count")
        facts, cases = basis.commitments(graph, cap, stages, name, 10000)
        require(json.loads(encode(facts)) == plan["reports"][name]["starts"], "stale control summary")
        for batch, trials in cases.items():
            expected[batch].extend(trials)
    require(json.loads(encode(expected)) == plan["plans"], "missing or altered frozen path")


class Ledger:
    """Require an explicit dispatch, then a real sample reference for each receipt."""

    def __init__(self, stream):
        self.rows = map(json.loads, stream)
        self.samples, self.screens = [], []
        self.identities = set()
        self.begin = self.time = 0

    def take(self, kind, **fields):
        row = next(self.rows, None)
        require(row and row["kind"] == kind and all(row[k] == v for k, v in fields.items()), f"missing {kind}")
        require(row["time_ns"] >= self.time, "nonmonotone ledger")
        self.time = row["time_ns"]
        self.begin = self.begin or self.time
        return row

    def receipt(self, command, **ticket):
        self.take("dispatch", **ticket, command=command)
        row = next(self.rows, None)
        require(row and row["time_ns"] >= self.time, "truncated receipt")
        if row["kind"] == "sample":
            self.time = row["time_ns"]
            header, images = row["header"], row["frames"]
            identity = sha256(encode([header, images])).digest()
            require(identity not in self.identities and row["sample"] == len(self.samples), "duplicate sample")
            require(images and all(len(image) == 64 and all(len(r) == 64 for r in image) for image in images),
                    "missing screen")
            self.identities.add(identity)
            self.samples.append((header, images, identity))
            self.screens.append([sha256(bytes(v for line in image for v in line)).digest() for image in images])
            row = self.take("receipt", **ticket, sample=row["sample"])
        require(row["kind"] == "receipt" and all(row[k] == v for k, v in ticket.items())
                and 0 <= row["sample"] < len(self.samples), "invalid receipt")
        self.time = row["time_ns"]
        header, frames, identity = self.samples[row["sample"]]
        action, x, y = command
        expected = dict(id=action, data=dict(x=x, y=y) if action == 6 else {})
        require(header["action_input"] == expected, "reply describes another command")
        return row["sample"], header, frames, identity


def occupancy(graph, numbers, frame):
    blocks = [[frame[y][x] for x, y in pts] for pts in graph["cells"]]
    require(all(len(set(p)) == 1 for p in blocks), "observed member split")
    occupied = tuple(i for i, p in enumerate(blocks) if p[0] == graph["color"])
    require(occupied in numbers, "unknown occupancy")
    return numbers[occupied], [x for block in blocks for x in block]


class Histories:
    """Compare repeated state/command pairs across actual public prefixes.

    A history is a tuple of exact sample IDs since RESET, including action
    echoes, public headers and all frames. A repeated session alone does not
    count as a new context. Full screens and member values remain separate.
    """

    def __init__(self):
        self.data, self.occurrences = {}, Counter()

    def add(self, level, edge, occupied, prefix, sample, before, after, outcome, ticket):
        self.occurrences[level] += 1
        rows = self.data.setdefault(level, {}).setdefault(edge, {})
        key = tuple(prefix), sample
        if key not in rows:
            rows[key] = (outcome, occupied, bytes(before), bytes(after), ticket)

    def report(self, screens):
        summary = {}
        for level, groups in self.data.items():
            counts = Counter(occurrences=self.occurrences[level], edges=len(groups),
                             outcome_conflicts=0, repeated_prefix_conflicts=0)
            witnesses = {}
            for (source, action), rows in sorted(groups.items()):
                starts = {h for h, _ in rows}
                outcomes = {r[0] for r in rows.values()}
                counts["distinct_prefix_actions"] += len(starts)
                counts["distinct_prefix_replies"] += len(rows)
                counts["repeated_prefix_conflicts"] += len(rows) > len(starts)
                counts["outcome_conflicts"] += len(outcomes) > 1
                counts["multiple_prefixes"] += len(starts) > 1
                counts["different_source_screen"] += len({screens[h[-1]][-1] for h in starts}) > 1
                counts["different_first_screen"] += len({screens[i][0] for _, i in rows}) > 1
                inputs = {r[2] for r in rows.values()}
                outputs = {r[3] for r in rows.values()}
                counts["different_source_members"] += len(inputs) > 1
                counts["different_result_members"] += len(outputs) > 1
                require(len(inputs) == len(outputs) == len({(r[2], r[3]) for r in rows.values()}),
                        "non-bijective member effect across histories")
                first = next(iter(rows.values()))
                if first[1] == 1:
                    counts["one_covered_edges"] += 1
                    counts["one_covered_multiple_prefixes"] += len(starts) > 1
                    counts["one_covered_different_members"] += len(inputs) > 1
                if len(inputs) > 1 and "member_binding" not in witnesses:
                    other = next(r for r in rows.values() if r[2] != first[2])
                    witnesses["member_binding"] = dict(source=source, key=action, tickets=[first[4], other[4]],
                                                        outcome=first[0], differing_cells=sum(
                                                            x != y for x, y in zip(first[2], other[2], strict=True)))
            require(counts["outcome_conflicts"] == 0, "inconsistent public outcome under same projection")
            summary[level] = dict(counts, witnesses=witnesses)
        return summary


def score_writes(tally, prior, proposed, actual, screen_edits):
    """Only the member bindings carry a prediction. Record outside changes separately."""
    writes = sum(a != b for a, b in zip(prior, proposed, strict=True))
    edits = sum(a != b for a, b in zip(prior, actual, strict=True))
    hits = sum(a != b and b == c for a, b, c in zip(prior, proposed, actual, strict=True))
    require(edits <= screen_edits, "incorrect screen denominator")
    exact = hits == writes == edits
    tally.update(dict(steps=1, writes=writes, hits=hits, member_edits=edits, screen_edits=screen_edits,
                      outside=screen_edits-edits, empty_member=int(edits == 0), empty_screen=int(screen_edits == 0),
                      exact_nonempty_member=int(exact and edits > 0),
                      exact_nonempty_screen=int(exact and screen_edits == edits > 0)))
    return exact, exact and edits == screen_edits


def replay(book, stages, studies, plans, prefix):
    histories, screen_diffs = Histories(), {}
    counts, reports, arrivals, forks, references, prefixes = {}, {}, [], [], {}, {}
    numbers = {k: {tuple(s): i for i, s in enumerate(v["graph"]["states"])} for k, v in studies.items()}
    for batch in ("arrivals", "held"):
        totals, checks, errors, types = Counter(), Counter(), Counter(), Counter()
        writes, lengths = {}, {}
        for trial, plan in enumerate(plans[batch]):
            name = plan["stage"]
            level = name.removesuffix("_rebound")
            graph = studies[level]["graph"]
            stage = stages[name]
            anchor = int(stage["before"])
            case = dict(batch=batch, trial=trial)
            book.take("open", **case, anchor=anchor)
            totals.update(dict(sessions=1, resets=1, prefix_actions=anchor, verified_prefix_receipts=anchor+1))
            history = []
            for n, (cmd, wanted, frames) in enumerate(prefix[:anchor+1]):
                sample, header, current, _ = book.receipt(cmd, **case, side="prefix", step=n)
                history.append(sample)
                require((n == 0 and cmd[0] == 0) or (0 < n and 1 <= cmd[0] <= 6), "invalid replay action")
                require(wanted == header and frames == current, "prefix divergence")
                checks["prefix_frames"] += len(frames)
            require(stage["reference"] == [v for col in zip(*current[-1], strict=True) for v in col],
                    "reference differs from final prefix frame")
            start, before = occupancy(graph, numbers[level], current[-1])
            chain, ids, actions = [start], [], []
            progress = header["levels_completed"]
            members_exact = screen_exact = True
            types[plan["kind"]] += 1
            for n, frozen in enumerate(plan["forecasts"], 1):
                cmd = frozen["command"]
                require(header["state"] == "NOT_FINISHED"
                        and sorted(stage["menu"]) == sorted(header["available_actions"])
                        and cmd[0] in stage["menu"] and 1 <= cmd[0] <= 6, "changed menu or inactive environment")
                sample, header, frames, identity = book.receipt(cmd, **case, side="test", step=n)
                totals["test_actions"] += 1
                actions.append(graph["bindings"].index(cmd))
                ids.append(sample)
                references[batch, trial, n] = identity
                actual, pixels = occupancy(graph, numbers[level], frames[0])
                require(actual == frozen["state"] and pixels == frozen["values"], "first-frame prediction differs")
                outcome = (actual, header["levels_completed"]-progress, header["state"],
                           tuple(sorted(header["available_actions"])), len(frames))
                hits = len(set(graph["targets"]).intersection(graph["states"][chain[-1]]))
                histories.add(level, (chain[-1], actions[-1]), hits, history, sample, before, pixels,
                              outcome, (batch, trial, n))
                pair = history[-1], sample
                if pair not in screen_diffs:
                    source = book.samples[history[-1]][1][-1]
                    screen_diffs[pair] = sum(a != b for x, y in zip(source, frames[0], strict=True)
                                             for a, b in zip(x, y, strict=True))
                window = "trigger" if outcome[1] else "continuing"
                tally = writes.setdefault(window, Counter())
                member, screen = score_writes(tally, before, frozen["values"], pixels, screen_diffs[pair])
                members_exact &= member
                screen_exact &= screen
                before = pixels
                history.append(sample)
                chain.append(actual)
                checks["test_frames"] += len(frames)
                checks["first_member_reads"] += len(pixels)
                completed = set(graph["states"][actual]) == set(graph["targets"])
                require(header["levels_completed"] == progress + int(completed) and not header["full_reset"]
                        and (not completed or n == len(plan["forecasts"])), "transition mismatch")
                require(len(frames) == 1+int(completed), "unclassified frame")
                for image in frames[1:]:
                    stale = [image[y][x] for group in graph["cells"] for x, y in group]
                    errors[sum(x != y for x, y in zip(stale, frozen["values"], strict=True))] += 1
            require(actions == plan["path"], "dispatched path differs")
            book.take("close", **case, issued=len(actions), after=header["levels_completed"])
            checks["completed"] += int(completed)
            lengths.setdefault(len(actions), Counter()).update(dict(
                trials=1, exact_member_paths=int(members_exact), all_screen_edits_written=int(screen_exact)))
            if batch == "arrivals":
                arrivals.append(dict(trial=trial, name=name, kind=plan["kind"], path=actions,
                                     chain=chain, ids=ids, completed=completed))
            else:
                cut = plan["cut"]
                source = chain[cut]
                before = (anchor, ids[:cut])
                require(prefixes.setdefault(source, before) == before, "unequal branch histories")
                require((source, actions[cut]) == (plan["state"], plan["choice"]), "wrong fork")
                forks.append(dict(trial=trial, source=source, key=actions[cut], after=chain[cut+1:],
                                  completed=completed, advances=plan["advances"], remaining=plan["remaining"],
                                  attrs=plan["attrs"]))
        counts[batch] = dict(totals)
        reports[batch] = dict(checks, stale_frame_mismatches=dict(errors), trial_types=dict(types),
                              writes=writes, lengths=lengths)
    book.take("finish", counts=counts, samples=len(book.samples))
    require(next(book.rows, None) is None, "extra ledger row")
    return counts, reports, arrivals, forks, references, histories.report(book.screens)


def arrival_review(plan, rows):
    result = {}
    for level, report in plan["reports"].items():
        graph = plan["studies"][level]["graph"]
        for stage, start in report["starts"].items():
            trials = [r for r in rows if r["name"] == stage]
            require(all(r["chain"][0] == start["start"] for r in trials), "changed start")
            winners = [r for r in trials if r["kind"] == "joint"]
            require(len({tuple(r["path"]) for r in winners}) == len(winners) == start["count"]
                    and all(r["completed"] and len(r["path"]) == start["minimum"] for r in winners),
                    "incomplete shortest-path execution")
            targets = []
            for task in start["targets"]:
                t = task["target"]
                stable, sets = Counter(), []
                for r in winners:
                    when = 1+max((i for i, s in enumerate(r["chain"]) if t not in graph["states"][s]), default=-1)
                    stable[str(when)] += 1
                require(dict(stable) == task["stable"], "wrong sustained arrival times")
                chosen = task["chosen"]
                selected, = [r for r in winners if r["path"] == chosen["path"]]
                for witness in task["witnesses"]:
                    if not witness["remaining"]:
                        continue
                    n = task["first"]
                    # An earlier target's path can be a proper prefix of a later witness.
                    lengths = {"one_step_probe": n+1, "first_then_finish": n+witness["remaining"]}
                    group = [r for r in trials if lengths.get(r["kind"]) == len(r["path"])
                             and r["path"][:n] == witness["path"]]
                    recover, = [r for r in group if r["kind"] == "first_then_finish"]
                    require(recover["completed"] and len(recover["path"]) == n+witness["remaining"]
                            and recover["chain"][n] == witness["state"], "incorrect recovery")
                    require(all(r["ids"][:n] == recover["ids"][:n] for r in group), "diverged before intervention")
                    branches = sorted((r["path"][-1], r["chain"][-1], r["trial"])
                                      for r in group if r["kind"] == "one_step_probe")
                    require([(k, s) for k, s, _ in branches] == list(enumerate(witness["choices"])),
                            "unverified first-arrival choice")
                    sets.append(dict(state=witness["state"], recovery_trial=recover["trial"],
                                     total=len(recover["path"]), keep=witness["keep"], probe_outcomes=branches))
                targets.append(dict(target=t, first=task["first"], stable=dict(stable),
                                    earliest_stable_trial=selected["trial"], first_then_recover=sets))
            result[stage] = dict(minimum=start["minimum"], shortest_verified=len(winners), targets=targets)
    return result


def historical_plan(commit, current, stages, batch):
    if batch == "arrivals":
        for key, old in zip(("initial", "joint"), commit["models"], strict=True):
            record = current["studies"][key]
            graph, model = record["graph"], old["model"]
            require(old["states"] == graph["states"] and old["table"] == graph["table"]
                    and old["layers"] == record["cap"]["layers"] and model["targets"] == graph["targets"]
                    and model["members"] == graph["cells"] and model["color"] == graph["color"]
                    and [law["move"] for law in model["laws"]] == graph["moves"]
                    and [law["command"] for law in model["laws"]] == graph["bindings"], "other historical model")
            for start, prior in zip((key+"_rebound", key), old["starts"], strict=True):
                stats = current["reports"][key]["starts"][start]
                require(prior["anchor"] == int(stages[start]["before"])
                        and all(prior[k] == stats[k] for k in ("start", "minimum", "count")), "different start")
                for task, prev in zip(stats["targets"], prior["targets"], strict=True):
                    require(all(task[k] == prev[k] for k in prev), "different historical arrival")
    for old, now in zip(commit["plans"], current["plans"][batch], strict=True):
        keys = ("kind", "path") if batch == "arrivals" else ("state", "target", "choice", "cut", "remaining")
        require(all(old[k] == now[k] for k in (*keys, "forecasts")), "different historical commitment")
        if batch == "held":
            require([old["held"], old["changed"]] == now["attrs"][2:]
                    and old["control"] == now["advances"], "prior control differs")
        anchor = old["anchor"] if batch == "arrivals" else commit["anchor"]
        require(anchor == int(stages[now["stage"]]["before"]), "prior prefix differs")


def compare_prior(path, references, plan, stages, holding, reports):
    """The archived study can never supply missing receipts or change current labels."""
    parent, logs = None, {}
    for batch, filename in (("arrivals", "trials"), ("held", "probes")):
        file = path/batch/(filename+".jsonl.gz")
        summary = read(file.with_name("summary.json"))
        require(summary["log_sha256"] == digest(file) and summary["capture_sha256"] == plan["capture"],
                "corrupt prior data or other learning source")
        samples, matched = {}, 0
        with gzip.open(file) as stream:
            line = next(stream)
            commit = json.loads(line)
            if parent is None:
                parent = sha256(line).hexdigest()
            else:
                require(parent == commit["parent_line_sha256"], "other parent commitment")
            historical_plan(commit, plan, stages, batch)
            for row in map(json.loads, stream):
                if row["kind"] == "done":
                    require(not stream.read(1), "extra prior data")
                    break
                if row["kind"] == "sample":
                    samples[row["sample"]] = sha256(encode([row["header"], row["images"]])).digest()
                    continue
                require(row["kind"] in ("receipt", "occurrence"), "unexpected prior event")
                actual = (samples[row["sample"]] if "sample" in row
                          else sha256(encode([row["header"], row["images"]])).digest())
                require(actual == references.pop((batch, row["trial"], row["step"]), None),
                        "current and archived replies differ")
                matched += 1
            else:
                raise ValueError("incomplete prior data")
        logs[batch] = dict(sha256=summary["log_sha256"], forecasts=len(commit["plans"]), replies=matched)
    require(not references, "missing prior reply")
    closure = path/"held"/"closure.json"
    old = read(closure)
    normalized = json.loads(encode(holding))
    normalized["checks"] = dict(first_frame_member_readings=reports["held"]["first_member_reads"],
                                protected_advances=reports["held"]["completed"])
    for k, v in old.items():
        require(normalized[k] == v, f"different prior property {k}")
    return dict(logs=logs, closure=digest(closure), first_commit=parent)


def audit(args):
    begin = time.perf_counter_ns()
    model = read(args.forecast)
    stages = model["stages"]
    start = read(args.sdk/"start.json")
    finish = read(args.sdk/"finish.json")
    ledger = args.sdk/"sdk.jsonl.gz"
    with gzip.open(args.plans) as stream:
        plan = json.load(stream)
    require(start["seal"] == digest(args.plans) and start["forecast"] == plan["forecast"] == digest(args.forecast)
            and start["rust_binary"] == plan["binary"] == model["binary"] and start["mode"] == "offline"
            and start["capture"] == model["source"] == digest(args.capture) == plan["capture"]
            and start["game"] == plan["game"] == args.capture.name.split(".")[0]
            and all(finish[k] == v for k, v in start.items()) and finish["ledger"] == digest(ledger),
            "input identity mismatch")
    require(start.get("inverse") == plan.get("inverse") == (digest(args.production) if args.production else None),
            "unsealed or missing Julia inverse certificate")
    identity = args.capture.parent/"identity.json"
    require(digest(identity) == start["base_ledger_hash"] and read(identity)["sdk"] == start["sdk"]
            and read(identity)["catalog_sha256"] == start["catalog"], "different source catalog")
    native = read(args.plans.parent/"native.json")
    require(native["seal"] == start["seal"] and native["reports"] == plan["reports"]
            and native["plans"] == {k: len(v) for k, v in plan["plans"].items()}, "different seal summary")
    checked_models(args.plans.parent, plan, stages)
    prefix = prefix_history(args.capture, max(int(s["before"]) for s in stages.values()))
    with gzip.open(ledger) as stream:
        book = Ledger(stream)
        book.take("seal", **start)
        results = replay(book, stages, plan["studies"], plan["plans"], prefix)
        counts, reports, arrivals, probes, refs, contexts = results
    require(counts == finish["counts"] and len(book.samples) == finish["samples"], "incorrect SDK counts")
    paths = arrival_review(plan, arrivals)
    joint = plan["studies"]["joint"]
    holding = interventions(joint["graph"], joint["cap"]["layers"], probes)
    production = (compare_production(args.production, plan, stages, holding, probes, arrivals, book.samples)
                  if args.production else None)
    reviewed = time.perf_counter_ns()
    history = compare_prior(args.reference, refs, plan, stages, holding, reports) if args.reference else None
    report = dict(inputs=finish, sdk_start_ns=book.begin, sdk_finish_ns=book.time, batches=reports, arrivals=paths,
                  holding=holding, production=production, historical_crosscheck=history, audit_ns=reviewed-begin,
                  cross_history=contexts,
                  historical_ns=time.perf_counter_ns()-reviewed if history else None,
                  implementation={p.name: digest(p) for p in Path(__file__).parent.glob("v21_inverse_review*")
                                  if p.suffix in (".py", ".g", ".json", ".jl")})
    basis.save(args.output, report)
    print(encode(counts).decode())
    print(encode({k: holding[k] for k in ("outcomes", "suffix_actions", "partition_sizes", "updated")}).decode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("capture", "forecast", "plans", "sdk", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--reference", type=Path, help="Optional archived study evidence for a final cross-check")
    parser.add_argument("--production", type=Path, help="Julia inverse projection of the same committed.json")
    audit(parser.parse_args())

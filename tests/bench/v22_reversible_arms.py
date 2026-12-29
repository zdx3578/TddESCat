"""Compare both first actions, then the same caller from each measured branch.

Each follow-up is explicitly diagnostic. If the chosen preparation would not
legitimately rebind, this does not create a control execution for it. Even when
it would, the original trial remains sealed and the branch gives no vote.
"""
import argparse
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, digest, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_operational import legal, require  # noqa: E402
from scripts.v22_route_scope import inverse, measure  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_prefix import raw_samples  # noqa: E402
from tests.bench.v22_handoff_arms import continuous, eligible, forecast, sample  # noqa: E402
from tests.bench.v22_reversible_opportunities import audit, valuation  # noqa: E402


def learning(previous, updated, actual, members):
    """Same immediate screen, action and earlier data. Only omit the new sample."""
    expected = np.asarray(actual)
    old, new = np.asarray(previous), np.asarray(updated)
    require(expected.shape == old.shape == new.shape and expected.ndim == 2, "different forecast domains")
    mask = np.zeros_like(expected, dtype=bool)
    for x, y, _ in members:
        require(0 <= x < mask.shape[1] and 0 <= y < mask.shape[0] and not mask[y, x], "invalid member")
        mask[y, x] = True

    def profile(sites):
        a, b = (old != expected) & sites, (new != expected) & sites
        return dict(previous=int(a.sum()), updated=int(b.sum()), changed=int(((old != new) & sites).sum()),
                    fixed=int((a & ~b).sum()), added=int((b & ~a).sum()), avoided=int(a.sum()-b.sum()))

    return dict(all=profile(True), goal=profile(mask), outside=profile(~mask))


def comparison(generated, arms):
    """Positive net favours the proposal. Positive extra_outside means more change."""
    require(generated in ("selected", "alternative"), "incorrect intervention orientation")
    if not all(r and r["goal"] for r in arms.values()):
        return None
    left, right = arms[generated], arms["alternative" if generated == "selected" else "selected"]
    return dict(net=left["goal"]["net"]-right["goal"]["net"],
                extra_outside=left["goal"]["net_outside"]-right["goal"]["net_outside"],
                progress=left["progress"]-right["progress"],
                avoided=left["reading"]["all"]["avoided"]-right["reading"]["all"]["avoided"],
                extra_errors=left["reading"]["all"]["updated"]-right["reading"]["all"]["updated"])


def guard_wires(folder, schedule, report, seal):
    wires, records = {}, {}
    for job in schedule["jobs"]:
        game = job["game"]
        root = folder/game/"generated"
        commitments = read(root/"scheduled.json")
        batch = read(root/"summary.json")
        stamp = file_digest(root/"scheduled.json")
        require(batch["seal"] == stamp and batch["game"] == game and game not in records, "different paired trial")
        records[game] = dict(seal=stamp, report=file_digest(root/"summary.json"))
        series = zip(job["plans"], job["cases"], commitments, batch["receipts"], strict=True)
        for idx, (contract, task, prior, paid) in enumerate(series):
            n = contract["step"]
            require(prior["plan"] == contract and contract["id"] == task["pair"] and n == task["step"]
                    and prior["reuse"] is paid["reuse"] is None and paid["index"] == idx, "missing guarded wire")
            for label in ("selected", "alternative"):
                key = game, contract["prefix"], tuple(contract[label])
                require(key not in wires, "duplicate old guard arm")
                wires[key] = (root/label/(str(idx)+".jsonl.gz"), stamp, paid["arms"][label])
                if task["successor"]:
                    [call] = [r for r in report["callers"] if r["game"] == game and r["step"] == n]
                    second = call["arms"][label]["second"]
                    if second:
                        wire = folder/game/("caller-"+str(n))/(label+".jsonl.gz")
                        wires[(*key, tuple(task["caller"]))] = (wire, seal, second)
    return wires, dict(commit=seal, summary=file_digest(folder/"summary.json"), pairs=records)


def prior_wires(folders):
    wires, stamps = {}, []
    for folder in folders:
        old, stamp = archived(folder)
        require(wires.keys().isdisjoint(old), "repeated historic probe")
        wires.update(old)
        stamps.append(stamp)
    return wires, stamps


def archived(folder):
    """Read an older sealed set of full-menu probes. Key each wire independently."""
    wires = {}
    schedule, report = read(folder/"commit.json"), read(folder/"summary.json")
    seal = file_digest(folder/"commit.json")
    require(report["seal"] == seal, "unsealed peer")
    if schedule.get("caller_policy") == "both branches of paid prepares":
        return guard_wires(folder, schedule, report, seal)
    require(schedule["authority"] == "isolated_measurement", "undocumented peer")
    for case in schedule["cases"]:
        n = case["step"]
        rows = [r for r in report["results"] if r["step"] == n]
        for i, (cmd, row) in enumerate(zip(case["first"], rows, strict=True)):
            key = schedule["game"], case["prefix"], tuple(cmd)
            name = f"step-{n}-first-{i}"
            stamp = folder/(name+".json")
            old = read(stamp)
            require(old["seal"] == seal and old["command"] == row["command"] == cmd
                    and old["evidence"] == row["evidence"] and key not in wires, "crossed prior action")
            wires[key] = (folder/(name+".jsonl.gz"), seal, row["evidence"])
            for j, (caller, payment) in enumerate(zip(old["calls"], row["payments"], strict=True)):
                new = (*key, tuple(caller))
                require(payment["caller"] == caller and new not in wires, "crossed prior continuation")
                wires[new] = (folder/(name+f"-second-{j}.jsonl.gz"), file_digest(stamp), payment["evidence"])
    return wires, dict(commit=seal, summary=file_digest(folder/"summary.json"))


def suite(sources, reuse):
    """Audit every row, including declined and previously expired proposals."""
    wires, legacy = prior_wires(reuse)
    audits, histories, pairs = [], {}, {}
    for source in sources:
        report, data = audit(source)
        require(report["source"] not in histories, "duplicate source")
        histories[report["source"]] = data
        audits.append(report)
        for case in report["cases"]:
            game, prefix = case["game"], case["prefix"]
            caller = case["caller"]
            entry = pairs.setdefault(case["key"], dict(game=game, prefix=prefix, actions=[], caller=caller,
                                                       claims=[]))
            if not entry["actions"]:
                for cmd in sorted([case["selected"], case["alternative"]]):
                    key = game, prefix, tuple(cmd)
                    entry["actions"].append(dict(command=cmd, old_first=key in wires,
                                                 old_second=(*key, tuple(caller)) in wires))
            entry["claims"].append(dict(source=report["source"], step=case["step"], id=case["plan"]["id"]))
    schedule = dict(schema=1, authority="diagnostic_only", control=False, credit=False,
                    rule="prior_signed_pair_no_gain_common_caller_if_legal", legacy=legacy, audits=audits, pairs=pairs)
    return schedule, histories, wires


def forecast_before(case, history):
    """Discard the ineligible portion of the original trajectory, even on a fork."""
    allowed = case["reads"]
    prior = history[-len(allowed):]
    require(prior and sorted(x["event"] for x in prior) == allowed and prior[-1]["event"] == case["before"],
            "withdrawn or discontinuous samples")
    samples = raw_samples(prior)
    start = prior[-1]["response"]
    current = start["frame"][-1]
    predicted = {}
    for label in ("selected", "alternative"):
        _, value = forecast(samples, start, case[label])
        original = np.array(current)
        for x, y, v in case["plan"]["predicted"][label]:
            original[y, x] = v
        require(np.array_equal(value, original), "different pre-action prediction")
        predicted[tuple(case[label])] = value
    return samples, predicted


def caller_claim(case, samples, prior, first, action, ref):
    """Freeze both predictions before the follow-up, including rejected binders."""
    if not continuous(prior, first):
        return dict(status="boundary"), None
    caller = case["caller"]
    if not legal(caller, np.asarray(first["frame"][-1]), first["available_actions"]):
        return dict(status="unavailable"), None
    extended = [*samples, sample(prior, first, action, ref, case["before"])]
    _, initial = forecast(samples, first, caller)
    table, updated = forecast(extended, first, caller)
    binding = eligible(case["proof"]["use"], prior, first, table)
    return dict(binding, before=digest(initial.tolist()), after=digest(updated.tolist())), (initial, updated)


def report_arm(case, history, label, predicted, first, certificate, guesses, last):
    n, item = case["step"], case["proof"]["use"]
    prior = history[n-1]["response"]
    before = prior["frame"][-1]
    good = continuous(prior, first)
    follower = good and last and continuous(first, last)
    resolved = bool(label == "selected" and n+1 < len(history)
                    and list(history[n+1]["action"]) == item["consumer"])
    if label == "selected":
        require(history[n]["response"] == first, "selected action failed to replay")
        if resolved and last:
            require(history[n+1]["response"] == last, "issued continuation failed to replay")
    measure_first = measure(case["scope"], case["plan"], before, first["frame"], label) if good else None
    reading = learning(*guesses, last["frame"][-1], item["output"]) if follower else None
    receipt = (valuation(case["scope"], item, before, first["frame"], last["frame"]) if follower else None)
    return dict(command=case[label], issued=label == "selected", actual_next=resolved, diagnostic=True,
                readiness=certificate["status"], error=int((predicted != first["frame"][-1]).sum()) if good else None,
                first=measure_first, goal=receipt, reading=reading,
                immediate=first["levels_completed"]-prior["levels_completed"],
                progress=last["levels_completed"]-prior["levels_completed"] if last else None)


def subset(schedule, frozen):
    """Verify a projection while keeping every note, action and prior witness of each requested source."""
    selected = {r["source"] for r in schedule["audits"]}
    visible = [r for r in frozen["audits"] if r["source"] in selected]
    indices, pairs = {}, {}
    for key, pair in frozen["pairs"].items():
        slots = [j for j, c in enumerate(pair["claims"]) if c["source"] in selected]
        if slots:
            indices[key] = slots
            pairs[key] = dict(pair, claims=[pair["claims"][j] for j in slots])
    require(dict(frozen, audits=visible, pairs=pairs) == schedule, "different selected evidence")
    return indices


def project_outcomes(summary, indices):
    rows = [dict(r, reviews=[r["reviews"][j] for j in indices[r["pair"]]])
            for r in summary["records"] if r["pair"] in indices]
    return rows


def study(sources, folder, reuse, collect, *, single=False):
    schedule, histories, wires = suite(sources, reuse)
    require(schedule["pairs"], "no comparable prior return")
    require(not single or (not collect and len(sources) == 1), "read-only subset expected")
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(all(p["game"] in games for p in schedule["pairs"].values()), "unknown game")
        folder.mkdir()
        save(folder/"commit.json", schedule)
    frozen = read(folder/"commit.json")
    indices = subset(schedule, frozen) if single else {}
    require(single or frozen == schedule, "changed prior evidence or frozen requests")
    seal = file_digest(folder/"commit.json")
    service = official(bundle, folder) if collect else nullcontext(None)
    identities, stats, records = set(), Counter(), []
    cases = {(r["source"], c["plan"]["id"]): c for r in schedule["audits"] for c in r["cases"]}

    with service as base:
        def take(game, prefix, cmd, key, name, stamp):
            require(file_digest(folder/"commit.json") == seal, "changed order")
            wire = folder/(name+".jsonl.gz")
            if key in wires:
                require(not wire.exists(), "unexpected second physical copy")
                wire, stamp, previous = wires[key]
            elif base:
                capture_arm(base, game, prefix, cmd, wire, stamp)
            receipt, result = read_arm(game, prefix, cmd, wire, stamp)
            require(receipt["status"] in ("boundary", "aligned") and receipt["verified"] == len(prefix),
                    "unaligned branch")
            if key in wires:
                require(receipt == previous, "different historic evidence")
            for k in ("card", "guid"):
                require(receipt[k] and receipt[k] not in identities, "reused physical trial identity")
                identities.add(receipt[k])
            stats[("reused" if key in wires else "new")+("_first" if len(key) == 3 else "_second")] += 1
            return receipt, result

        for key, pair in schedule["pairs"].items():
            game, caller = pair["game"], pair["caller"]
            group, arms, trials = [], [], []
            stats.update(pairs=1, claims=len(pair["claims"]))
            for claim in pair["claims"]:
                case = cases[claim["source"], claim["id"]]
                history = histories[claim["source"]][game]
                require(history[case["step"]]["prefix"] == pair["prefix"], "different actual state")
                origin = history[:case["step"]]
                samples, predictions = forecast_before(case, origin)
                group.append((case, history, samples, predictions))
                arms.append({})
            prior = origin[-1]["response"]
            for i, task in enumerate(pair["actions"]):
                command = task["command"]
                name = key+"-"+str(i)
                start_key = game, pair["prefix"], tuple(command)
                first_receipt, first = take(game, origin, command, start_key, name, seal)
                forecasts, certificates = [], []
                ref = "probe/"+digest([command, first_receipt["sha256"]])
                for case, history, samples, _ in group:
                    certificate, guesses = caller_claim(case, samples, prior, first, command, ref)
                    certificates.append(certificate)
                    forecasts.append(guesses)
                ask = forecasts[0] is not None
                require(all((f is not None) == ask for f in forecasts), "different follow-up applicability")
                amendment = dict(seal=seal, action=command, evidence=first_receipt,
                                 proposed=caller, eligible=ask, forecasts=certificates, control=False)
                stamp = folder/(name+".json")
                if collect:
                    save(stamp, amendment)
                saved = read(stamp)
                declared = dict(saved, forecasts=[saved["forecasts"][j] for j in indices[key]]) if single else saved
                require(declared == amendment, "different caller, prior or forecast")
                second_receipt = last = None
                if ask:
                    crossed = [*origin, dict(action=tuple(command), response=first)]
                    second_receipt, last = take(game, crossed, caller, (*start_key, tuple(caller)),
                                                name+"-common", file_digest(stamp))
                require(read(stamp) == saved, "changed follow-up contract")
                trials.append(dict(command=command, first=first_receipt, second=second_receipt,
                                   amendment=file_digest(stamp)))
                for j, (case, history, _, predictions) in enumerate(group):
                    role = "selected" if command == case["selected"] else "alternative"
                    arms[j][role] = report_arm(case, history, role, predictions[tuple(command)], first,
                                               certificates[j], forecasts[j], last)
            reviews = []
            for j, (case, _, _, _) in enumerate(group):
                intervention = case["plan"]
                review = arms[j]
                joint = inverse(intervention, case["scope"], {k: r["first"] for k, r in review.items()})
                reviews.append(dict(arms=review, mode=intervention["mode"], generated=intervention["generated_arm"],
                                    delta=comparison(intervention["generated_arm"], review), inverse=joint))
            records.append(dict(pair=key, trials=trials, reviews=reviews))
    result = dict(seal=seal, counts=stats, records=records)
    if collect:
        save(folder/"summary.json", result)
    stored = read(folder/"summary.json")
    require(stored["seal"] == seal and file_digest(folder/"commit.json") == seal, "changed seal")
    if single:
        require(project_outcomes(stored, indices) == records, "changed subset outcome")
        result["source"] = schedule["audits"][0]["source"]
    else:
        require(stored == result, "different interventions or totals")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("collect", "review", "subset"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--reuse", type=Path, action="append", default=[])
    args = parser.parse_args()
    measured = study(args.archives, args.folder, args.reuse, args.operation == "collect",
                     single=args.operation == "subset")
    print(json.dumps(measured, sort_keys=True))

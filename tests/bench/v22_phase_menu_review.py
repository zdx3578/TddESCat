"""Recompute fixed-scope predictions and withdrawals for pre-enrolled, fresh menu trials."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path

from scripts.v22_capabilities import snapshot
from scripts.v22_operational import digest, require
from scripts.v22_phase_trials import collect, event_key
from tests.bench.v22_phase_holdout import ENROLLMENT, METHOD, Projection, checksum, frozen

STUDY = ENROLLMENT.with_name("29-menu-intent.json")
STAMP = "f1157ff6bbd521a9bc2b93ad1ff3d7b5165dd6abeae2be4318eb8186f1b29eef"


def enroll():
    require(checksum(STUDY) == STAMP and checksum(Path(frozen.__file__)) == METHOD,
            "changed enrollment or prior rule")
    protocol = json.loads(STUDY.read_bytes())
    source = STUDY.with_name("29-phase-holdout.json")
    require(checksum(source) == protocol["basis"], "changed selection data")
    old = json.loads(source.read_bytes())["cases"]
    net = {}
    for key, prior in old.items():
        if prior["attempted"] == 300:
            a = prior["summary"]["cells"]["candidate"]
            net[key] = a.get("wrong_right", 0)-a.get("right_wrong", 0)
    cases = protocol["cases"]
    codes = [row["game"].split("-")[0] for row in cases]
    require(len(net) == 25 and codes[:-1] == sorted(set(net)-{codes[-1]}, key=lambda k: (-net[k], k))[:2] and
            [net[k] for k in codes] == [row["prior_net"] for row in cases], "different study selection")
    return protocol


def verify_claim(plan, projection):
    if not plan["rows"]:
        require(projection is None, "extra projected reader")
        return
    require(projection and projection["version"] == 1 and projection["control"] is False and
            len(projection["rows"]) == len(plan["rows"]), "incomplete or promoted projected reader")
    # Native support references label the response by its entry in the
    # settled prefix. Entry zero is the reset or new boundary, never a label.
    positions = {event: i for i, event in enumerate(plan["reads"]) if i}
    expected = []
    for row in plan["rows"]:
        active = [positions[e] for e in row["projection"]["active"]]
        joint = min((positions[e] for e in row["joint_sources"]), default=0)
        expected.append(dict(program=row["program"], value=row["raw"], path=row["projection"]["path"],
                             joint=joint, active=active, status=row["status"]))
    require(digest(projection["rows"]) == digest(expected), "original rule disagrees with native issue")


def verify_payment(expected, actual):
    if not expected["counts"]["announced"]:
        require(actual is None, "extra projection payment")
        return
    require(actual and all(digest(expected[k]) == digest(actual[k]) for k in ("counts", "reasons")),
            "original rule disagrees with native counts")
    for field in ("cells", "groups"):
        for mode in ("raw", "candidate", "joint"):
            require(digest(expected[field][mode]) == digest(actual[field][mode]), "different paid transition")


def example(plan, step, event, frames, active, examples):
    """Count actual colour changes, distinct from members of a changed tuple."""
    changes = Counter()
    for row in plan["rows"]:
        frame = frames[row["phase"]-1] if active and row["phase"] <= len(frames) else None
        for i, (x, y) in enumerate(row["members"]):
            prior, next_value = row["old"][i], row["candidate"][i]
            actual = frame[y][x] if frame is not None else None
            if prior != next_value:
                status = ("boundary" if not active else "unknown" if frame is None else
                          "fixed" if actual == next_value else "added" if prior == actual else "both_wrong")
                changes[status] += 1
            elif row["raw"] is None and actual is not None:
                status = "missing"
            else:
                continue
            if status not in examples:
                examples[status] = dict(step=step, **event, command=plan["command"], phase=row["phase"],
                                        x=x, y=y, prior=prior, proposed=None if status == "missing" else next_value,
                                        actual=actual, program=row["program"], status=row["status"],
                                        coherent=row["coherent"], support=row["support"],
                                        active=row["projection"]["active"], original=row["sources"])
    return changes


def verify(protocol, case, directory):
    trace = directory/"paid.jsonl.gz"
    stamp = checksum(trace)
    experiment = Projection()
    ref = prior = None
    samples = {}
    pairs, lengths, colours = Counter(), Counter(), Counter()
    changes = []
    with gzip.open(trace, "rb") as stream:
        for raw in stream:
            row = json.loads(raw)
            if row["kind"] == "menu":
                question = row["value"]["proposal"]
                if question and question["previous"] is not None:
                    pairs[question["previous"][0], question["command"][0]] += 1
            if row["kind"] != "issued":
                continue
            n = row["step"]
            require((n == 0) == (prior is None), "unexpected reset")
            if n:
                issue = row["value"]["decision"]["generated_reads"]
                plan = experiment.prepare(prior, ref, issue, row["value"]["command"])
                verify_claim(plan, issue.get("phase_projection"))
            # Only now is the paid observation visible to this observer.
            reply, settled = json.loads(next(stream)), json.loads(next(stream))
            require(reply["kind"] == "reply" and settled["kind"] == "settled" and
                    n == reply["step"] == settled["step"], "crossed receipt")
            data = reply["value"]
            following = event_key(reply["previous"], n, data)
            if n:
                event = dict(event_id=following, before_ref=ref)
                active = settled["value"]["boundary"] == "continuous"
                experiment.settle(plan, event, prior, data, continuous=active)
                verify_payment(experiment.rows[-1], settled["value"]["check"]["generated_reads"].get("phase_projection"))
                lengths[len(data["frame"])] += 1
                delta = example(plan, n, event, data["frame"], active, samples)
                if delta:
                    colours.update(delta)
                    changes.append(dict(step=n, command=plan["command"], changes=delta))
            prior, ref = data, following
    # The production verifier independently binds the menu, actual boundary,
    # SDK command echo, pre-issued contract, per-step summary, and full chain.
    study = collect(case["game"], protocol["calls_per_game"], directory, from_menu=True)
    require(study["trace"] == checksum(trace) == stamp and study["menu"]["attempted"] == len(experiment.rows),
            "changed or incomplete menu trial")
    blobs = snapshot(study["producer"], protocol["sources"])
    require({k: sha256(v).hexdigest() for k, v in blobs.items()} == protocol["sources"], "changed execution source")
    stats = experiment.result(case["game"])
    native = study["phase_projection"]
    paid = native["cells"].get("candidate", {})
    require(colours["fixed"] == paid.get("wrong_right", 0) and colours["added"] == paid.get("right_wrong", 0)
            and colours.total()-colours["boundary"] <= native["counts"].get("differs", 0),
            "inconsistent member difference")
    observations = dict(pairs=[[a, b, count] for (a, b), count in sorted(pairs.items())],
                        frame_counts=sorted(lengths.items()), different_colours=colours, by_step=changes)
    return dict(**case, producer=study["producer"], intent=study["intent"], trace=stamp, chain=study["chain"],
                menu=study["menu"], receipts=study["totals"], projection=study["phase_projection"],
                withdrawn=stats["withdrawn"], with_deletion=stats["with_deletion"],
                frozen=stats["prefix_hash"], examples=samples, observations=observations)


def run(root):
    protocol = enroll()
    cases = [verify(protocol, case, root/(case["game"].split("-")[0]+"-r01")) for case in protocol["cases"]]
    require(len({row["producer"] for row in cases}) == 1, "mixed producer builds")
    return dict(protocol=STAMP, rule=METHOD, ordinary_credit=False, cases=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.root)
    with args.output.open("x") as output:
        json.dump(report, output, ensure_ascii=False, indent=2, sort_keys=True)
        output.write("\n")

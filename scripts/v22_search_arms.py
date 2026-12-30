"""对每次移除搜索绑定引发的改令另开两局。只检验事前承诺的一步读数。"""
from collections import Counter
from contextlib import ExitStack

import numpy as np

from scripts import v22_forks as forks
from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_operational import legal, require

SIDES = ("selected", "alternative")


def schedule(rows):
    """The allow-list contains only pre-dispatch fields. No result-based selection."""
    plans = []
    for row in rows:
        if "search_experiment" not in row:
            continue
        trial = row["search_experiment"]
        proposed = trial["status"] == "proposal"
        require(proposed == (trial["without"] is not None) and trial["changed"] is
                (proposed and trial["selected"] != trial["without"]), "missing binding ablation")
        if not trial["changed"]:
            continue
        item = {k: row[k] for k in ("step", "before", "prefix", "command", "decision")}
        item.update({k: trial[k] for k in ("selected", "served", "problem", "trigger", "binding",
                                           "offered", "seal", "prior", "sites", "values", "reference")})
        other = trial["without"]
        plans.append(dict(item, alternative=other, excluded="isolated" if 7 in (item["selected"][0], other[0])
                          else None))
    return plans


def fixtures(history, plans):
    commands = {h["command"]: i for i, h in enumerate(history)}
    require(len(commands) == len(history) and len({p["command"] for p in plans}) == len(plans),
            "ambiguous binding removal")
    items = []
    for p in plans:
        i = commands.get(p["command"])
        require(i and all(history[i][k] == p[k] for k in ("prefix", "decision", "step"))
                and p["before"] == history[i-1]["event"] and list(history[i]["action"]) == p["selected"]
                and p["selected"] != p["alternative"] and (not p["served"] or p["selected"] == p["offered"])
                and p["binding"] and p["seal"] and p["values"], "crossed search probe or stale prefix")
        prior = history[i-1]["response"]
        frame = np.asarray(prior["frame"][-1])
        sites = p["sites"]
        require(sites and len(set(sites)) == len(sites) and
                all(1 <= k <= frame.size and frame.flat[k-1] == p["prior"] for k in sites),
                "unbound comparison member")
        isolated = 7 in (p["selected"][0], p["alternative"][0])
        require(p["excluded"] == ("isolated" if isolated else None) and
                all(cmd[0] in range(1, 8) and legal(cmd, frame, prior["available_actions"])
                    for cmd in (p["selected"], p["alternative"], p["offered"])), "unavailable arm")
        if not isolated:
            items.append(dict(p, index=i))
    return items


def measure(item, initial, reply):
    last = np.asarray(reply["frame"][-1])
    require(last.shape == initial.shape, "unverified screen basis")
    indices = np.asarray(item["sites"])-1
    actual = last.ravel()[indices]
    outside = int(np.count_nonzero(last != initial) - np.count_nonzero(actual != item["prior"]))
    errors = [int(np.count_nonzero(actual != x)) for x in item["values"]]
    return dict(actual=actual.tolist(), errors=errors, hit=errors[0] == 0, outside=outside,
                reference=int(np.count_nonzero(actual != item["reference"])),
                unchanged=int(np.count_nonzero(actual != item["prior"])))


def outcome(item, history, arms, replies):
    i = item["index"]
    result = dict(step=item["step"], binding=item["binding"], served=item["served"], arms=arms,
                  reproduced=replies["selected"] == history[i]["response"], verdict="unknown", causal_credit=False)
    if not item["served"] or not result["reproduced"] or any(arms[k]["status"] != "aligned" for k in SIDES):
        return result
    initial = np.asarray(history[i-1]["response"]["frame"][-1])
    values = {k: measure(item, initial, replies[k]) for k in SIDES}
    left, right = (values[k]["hit"] for k in SIDES)
    # The alternative realizes a different command. Measure the frozen target on that
    # arm without representing the selected command's prediction as its forecast.
    result.update(measurements=values, verdict=(("both" if right else "selected_only") if left else
                                                ("alternative_only" if right else "neither")))
    return result


def run(bundle, root, game, history, plans):
    items = fixtures(history, plans)
    dest = root/"search"
    dest.mkdir()
    path = dest/"schedule.json"
    save(path, dict(game=game, plans=plans))
    seal = file_digest(path)
    if items:
        with ExitStack() as stack:
            bases = {}
            for side in SIDES:
                (dest/side).mkdir()
                bases[side] = stack.enter_context(forks.official(bundle, dest/side))
            for pos, item in enumerate(items):
                for side in SIDES:
                    require(file_digest(path) == seal, "altered prospective search arm")
                    wire = dest/side/(str(pos)+".jsonl.gz")
                    forks.capture_arm(bases[side], game, history[:item["index"]], item[side], wire, seal)
    require(file_digest(path) == seal, "changed paired schedule")
    result = replay(root, game, history, plans, set())
    save(dest/"summary.json", result)
    return result


def replay(root, game, history, plans, identities):
    dest = root/"search"
    items = fixtures(history, plans)
    path = dest/"schedule.json"
    require(forks.read(path) == dict(game=game, plans=plans), "changed experiment schedule")
    seal = file_digest(path)
    expected = {str(i)+".jsonl.gz" for i in range(len(items))}
    for side in SIDES:
        require({p.name for p in (dest/side).glob("*.jsonl.gz")} == expected, "missing or extra search arm")
    cases = []
    for pos, item in enumerate(items):
        arms, replies = {}, {}
        for side in SIDES:
            wire = dest/side/(str(pos)+".jsonl.gz")
            require(wire.resolve(strict=True).is_relative_to(root.resolve()), "external search exchange")
            arms[side], replies[side] = forks.read_arm(game, history[:item["index"]], item[side], wire, seal)
            for field in ("guid", "card"):
                key = (field, arms[side][field])
                require(key[1] and key not in identities, "repeated search environment")
                identities.add(key)
        cases.append(outcome(item, history, arms, replies))
    return dict(game=game, seal=seal, planned=len(plans), excluded=len(plans)-len(items), cases=cases)


def review(root, game, history, plans, identities):
    actual = replay(root, game, history, plans, identities)
    require(actual == forks.read(root/"search"/"summary.json"), "search pair differs from raw exchange")
    return actual


def statistics(reports):
    cases = [c for report in reports for c in report["cases"]]
    return dict(planned=sum(r["planned"] for r in reports), excluded=sum(r["excluded"] for r in reports),
                arms=2*len(cases), served=sum(c["served"] for c in cases),
                selected_reproduced=sum(c["reproduced"] for c in cases),
                verdicts=dict(Counter(c["verdict"] for c in cases)), causal_credit=False)

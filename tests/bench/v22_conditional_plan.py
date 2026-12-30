"""Freeze all distinct conditional proposals, including lost and retained votes."""
from collections import Counter

from scripts.v22_forks import file_digest, read, timeline
from scripts.v22_operational import digest, require
from tests.bench.v22_dispatch_schedule import attest
from tests.bench.v22_purpose_arms import obligation
from tests.bench.v22_purpose_wires import freeze


def changed(prior, row):
    keys = ("step", "segment", "before", "event", "prefix", "decision", "selected", "original")
    require(all(prior[k] == row[k] for k in keys), "detached original proof, opportunity or action")
    old, new = prior["alternate"], row["alternate"]
    if new == old:
        require(row["vote"] == prior["vote"], "same candidate changed the original ballot")
        return False
    require(new and old and prior["vote"] and row["vote"]
            and all(row["vote"][k] == prior["vote"][k] for k in ("old_vote", "deletion", "original", "without"))
            and row["selected"] == row["vote"]["original"], "different original or removal vote")
    current, proposal = new["purpose"], new["offer"]
    require(old["purpose"]["selection"] == current["previous_kind"] in ("experiment", "abstain")
            and current["previous"] == old["purpose"]["replacement"] and current["selection"] == "conditional"
            and current["admitted"] == 0 and current["control"] is False and current["missing_terminal"] > 0
            and current["completion"]["supports"] and proposal["kind"] == "prepare"
            and proposal["plan"]["holds"] and proposal["command"] == row["vote"]["proposed"]
            and proposal["command"] in proposal["plan"]["unknown"]
            and proposal["command"] not in proposal["plan"]["possible"], "not a strictly conditional offer")
    return True


def interventions(prior, current, old):
    vote, previous = current["vote"], prior["vote"]
    labels = dict(original=vote["original"], previous=old, baseline=previous["choice"],
                  baseline_offer=previous["proposed"], candidate=vote["choice"],
                  proposed=vote["proposed"], removed=vote["without"])
    for tag, row in (("denied", current), ("prior_denied", prior)):
        for j, other in enumerate(row["changes"]):
            if other["exclude"]:
                labels[f"{tag}-{j}"] = other["vote"]["choice"]
    return labels


def opportunity(game, current, prior, public, stream, index):
    h = stream[index]
    path = public/"decisions"/(h["command"]+".json")
    require(all(h[k] == current[k] for k in ("event", "step", "prefix", "decision"))
            and file_digest(path) == h["decision"] and list(h["action"]) == current["selected"]
            and stream[index-1]["event"] == current["before"], "not the original active prefix")
    decision = read(path)
    case = freeze(current, decision, game, index, stream[index-1]["response"], ({}, {}))
    case["baseline"] = digest(prior)
    case["condition"] = current["alternate"]["purpose"]
    if prior["alternate"]["offer"]:
        case["uses"]["baseline"] = obligation(prior["alternate"]["offer"])
    case["labels"] = interventions(prior, current, decision["generated_route"]["offer"]["command"])
    case["offers"] = list(map(list, sorted({tuple(k) for k in case["labels"].values() if k})))
    case["callers"] = list(map(list, sorted({tuple(v["consumer"]) for v in case["uses"].values()})))
    return case


def roster(root, baseline, expected, proposal, announced):
    previous = attest(baseline, expected)
    current = attest(proposal, announced)
    source = current["source"]
    require(previous["source"] == source and previous["proposal"] == current["proposal"]
            and "conditional" not in previous and current["conditional"]
            and current["games"].keys() == previous["games"].keys() == set(source["games"])
            and file_digest(root/"manifest.json") == source["manifest"], "changed historical stage")
    for entry, folder in ((previous, baseline), (current, proposal)):
        require(entry["verified"] and not entry["public_credit"] and not entry["authority"]
                and file_digest(folder/"observations.jsonl") == entry["transcript"], "unverified comparison")
    return previous, current


def schedule(root, baseline, expected, proposal, announced, earlier):
    previous, current = roster(root, baseline, expected, proposal, announced)
    count = {}
    tasks = []
    streams = {}
    for game in current["source"]["games"]:
        old, new = [r["games"][game] for r in (previous, current)]
        require(all(new[k] == old[k] for k in ("seal", "prefix", "resets", "authority")), "different payment")
        stats = Counter()
        pending = []
        for a, b in zip(old["rows"], new["rows"], strict=True):
            stats.update(actions=1, offered=int(bool(a["alternate"])))
            if changed(a, b):
                pending.append((a, b))
                stats.update(conditional=1, entered=int(bool(b["vote"]["ranked"])))
        count[game] = dict(stats)
        if not pending:
            continue
        public = root/"captures"/game/game/"public"
        stream = timeline(public, game)
        states = {r["event"]: j for j, r in enumerate(stream)}
        streams[game] = stream
        tasks.extend(opportunity(game, b, a, public, stream, states[b["event"]]) for a, b in pending)
    require(len(tasks) == len({(r["game"], r["prefix"]) for r in tasks}), "repeated trial")
    return dict(source=current["source"], baseline=expected, proposal=announced, population=count,
                rule="all_new_conditional_same_consumers", earlier=earlier, cases=tasks,
                credit=False, permission=False), streams

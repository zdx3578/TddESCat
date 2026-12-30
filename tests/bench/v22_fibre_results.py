"""Read sealed protocol-8 replies after review. No learner or SDK process is launched."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from tests.bench.v22_branch_outcomes import rolls
from tests.bench.v22_fibre_sdk import census, enrollment, seed
from tests.bench.v22_ordered_query import bind, origin

IDENTITY = "14ab81d171e87c8b889f67b06f60272d20bb692fd1e48d4053077ff71dec54b7"
SEALED = {
    "develop": "c2625665dfe5f521eb0e552d325453899e4682ca7fb92f88873b74ac4ac5a14d",
    "validate": "76935e3ff7ff862b467c96d6fef2e595c1b55d9ab58b093db3bd06665cd09fd2"
}


def authenticated(path, expected):
    require(file_digest(path) == expected, "changed signed study")
    return json.loads(path.read_bytes())


def accounting(charges):
    groups = defaultdict(set)
    members = Counter()
    for game, event, status in charges:
        groups[game, event].add(status)
        members[status] += 1
    return dict(members=members, events=len(groups), mixed=sum(len(v) > 1 for v in groups.values()))


def masks(c, direct, *, fresh, request, client):
    rival = direct["compare"]
    higher = direct["pair"] and rival["same_rows"] is None
    changed = higher and c["generation"] > 1 and rival["parent"] != c["answer"]
    first = changed and fresh and request
    return dict(higher=higher, against_constant=higher and c["answer"] != direct["original"]["cached"],
                beyond_complete_key=higher and not direct["full"],
                ambiguous_complete_key=higher and len(direct["full"]) > 1,
                different_complete_key=higher and len(direct["full"]) == 1 and c["answer"] not in direct["full"],
                matches_complete_key=higher and direct["full"] == [c["answer"]],
                necessary=changed, first_pair=first, first_unserved_client=first and client,
                first_no_global_key=first and not direct["full"],
                first_against_constant=first and c["answer"] != direct["original"]["cached"],
                first_unseen_diagram=first and direct["novel_shape"])


def observe(folder, game, body, proof):
    path = folder/(game+".jsonl.gz")
    require(file_digest(path) == body["wire"], "different raw capture")
    earlier = set()
    published = {proof["source"]["id"]: 0}
    owners = {}
    first = {}
    questions = set()
    count = Counter()
    records = defaultdict(list)
    group = None
    with gzip.open(path) as wire:
        for step, sent, raw, closure in rolls(map(json.loads, wire)):
            packet = sent["packet"]
            cmd = sent["command"]
            if not step:
                before = "opening/"+digest((packet, raw))
                require(closure == dict(ready=before, source=proof["source"]), "wrong initial generator")
                previous, prior = cmd, raw
                continue
            issue, paid = packet["issue"], closure["paid"]
            event = "measurement/"+digest([before, step, digest(packet), raw])
            plan = issue["plan"]
            offer, outcome = plan["fibre"], paid["fibre"]
            controls = packet["controls"]
            group = origin(prior, raw, cmd, previous, group, event)
            image = prior["frame"][-1]
            demand, _ = clients(issue["ticket"], before, cmd, image, bounded=True)
            require(controls["context"] == digest((image, cmd)) and paid["seal"] == plan["seal"] and
                    plan["before"] == before and plan["command"] == cmd and paid["event"] == event and
                    paid["group"] == group and plan["sequence"] == step+proof["through"], "wrong command or origin")
            count.update(commands=1, unseen_inputs=controls["unseen"])
            current = set()
            for c, direct, r in zip(offer["calls"], controls["rows"], outcome["uses"], strict=True):
                port = (c["id"], c["member"])
                key = (c["purpose"], c["head"], c["member"])
                owner, at = owners[c["id"]]
                require(at < step and c["purpose"] == owner["purpose"] == "reuse" and
                        c["member"] in owner["members"] and c["member"] in demand[key[:2]] and
                        published[c["source"]] < step and port not in current and
                        r["call"] == direct["call"] == c["call"] and
                        c["answer"] == direct["compare"]["unbound"], "unbound or repeated program")
                current.add(port)
                payable = closure["boundary"] == "continuous" and group == event
                y, x = divmod(c["member"]-1, len(image[0]))
                truth = int(raw["frame"][-1][y][x] == c["head"]) if payable and c["answer"] is not None else None
                status = ("open" if c["answer"] is None else "unknown" if truth is None else
                          "supported" if truth == c["answer"] else "refuted")
                require(r["status"] == status and r["actual"] == truth, "incorrect payment")
                count.update(retained=1)
                count[status] += 1
                if truth is None:
                    continue
                groups = masks(c, direct, fresh=controls["unseen"], request=port not in earlier,
                               client=key not in questions)
                for name, applies in groups.items():
                    if applies:
                        records[name].append((game, event, status))
                        label = name+"_"+status
                        count[label] += 1
                        if label not in first:
                            first[label] = dict(step=step, event=event, before=before, call=c["call"], id=c["id"],
                                                member=c["member"], head=c["head"], source=c["source"],
                                                generation=c["generation"], introduced=published[c["source"]],
                                                repair=at, episodes=owner["events"], failed=owner["failure"],
                                                actual=truth, expected=c["answer"], comparisons=direct["compare"],
                                                original=direct["original"], full=direct["full"], checks=c["checks"])
            earlier.update(current)
            questions.update((role, value, n) for (role, value), members in demand.items() for n in members)
            for item in paid["repairs"]:
                owners[item["id"]] = (item, step)
            for child in outcome["revisions"]:
                require(child["id"] not in published and published[child["parent"]] < step and
                        body["children"][child["id"]]["event"] == event, "wrong revision date")
                published[child["id"]] = step
            previous, prior, before = cmd, raw, event
    for name in ("commands", "unseen_inputs", "retained", "open", "unknown", "supported", "refuted",
                 "necessary_supported", "necessary_refuted", "first_pair_supported", "first_pair_refuted"):
        require(count[name] == body["counts"].get(name, 0), "wrong denominator "+name)
    return dict(counts=count, first=first, independent={k: accounting(v) for k, v in records.items()}), records


def report(folder):
    proof = seed()
    contract = authenticated(folder/"identity.json", IDENTITY)
    split = enrollment(proof["source"]["id"])
    require(contract["enrollment"] == split and contract["method"] == proof["source"], "changed roster or seed")
    result = dict(seal=IDENTITY, authority=False, phases={})
    for phase, expected in SEALED.items():
        table = authenticated(folder/(phase+".json"), expected)
        reviewed = json.loads((folder/("review_"+phase)/"verified.json").read_bytes())
        require(reviewed == dict(identity=IDENTITY, report=expected) and table["identity"] == IDENTITY,
                "missing native review")
        games = {}
        details = {}
        totals = defaultdict(list)
        for game in split[phase]:
            item = authenticated(folder/(game+".json"), table["games"][game])
            games[game] = item
            audit, records = observe(folder, game, item, proof)
            for key, entries in records.items():
                totals[key].extend(entries)
            details[game] = dict(audit, termination=item["termination"], wire=item["wire"],
                                 structural=item["counts"].get("structural", 0),
                                 binary=item["counts"].get("binary_revisions", 0))
        require(census(games) == {k: table[k] for k in ("all", "largest", "without_largest")},
                "incomplete or misidentified group")
        omitted = table["largest"]
        result["phases"][phase] = dict(report=expected, games=details,
            summary={k: accounting(v) for k, v in totals.items()},
            without_largest={k: accounting(row for row in v if row[0] != omitted) for k, v in totals.items()})
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--review", action="store_true")
    args = p.parse_args()
    print(bind(args.output, report(args.folder), not args.review))

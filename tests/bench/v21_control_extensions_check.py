"""Independently check permission, source identifiability and rival scores without reading outcomes."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_control_extensions_compile as contacts
from tests.bench import v21_control_extensions_freeze as freeze
from tests.bench import v21_control_extensions_proofs as proofs
from tests.bench import v21_control_extensions_terms as terms
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, require, save


def sources():
    return freeze.sources() | {Path(__file__).name: digest(Path(__file__))}


def guard(folder):
    data = read(folder/"frozen.json")
    require(data["sources"] == freeze.sources() and data["arms"] == freeze.POLICY
            and data["public"] == contacts.PUBLIC and data["retained"] == contacts.AGENDA
            and data["files"] == {k: digest(folder/k) for k in ("proof.json", "agenda.jsonl.gz", "readings.jsonl.gz")},
            "unbound physical requests")
    return data


def origin(profile, examples, frame, required, counts):
    """Saturate a set of sites, independently of the quotient graph used in the generator."""
    observed = set().union(*(e.edits for e in examples))
    missing = set(required)-observed
    require(profile["missing"] == sorted(missing), "missing sites")
    if missing:
        require(not any(profile[k] for k in ("labels", "retained", "disputed", "complete", "resolved")),
                "unobserved source")
        return
    donors, ends = defaultdict(set), defaultdict(set)
    for i in observed:
        donors[tuple(e.before[i] for e in examples)].add(i)
        ends[tuple(e.after[i] for e in examples)].add(i)
    words = set(donors) | set(ends)
    groups = {w: donors[w] | ends[w] for w in words}
    rejected = set().union(*(groups[w] for w in words if len(donors[w]) != len(ends[w])))
    while True:
        new = set().union(*(indices for indices in groups.values() if rejected & indices))
        if rejected == new:
            break
        rejected = new
    values = {}
    disputed, kept = [], []
    for j, (w, label) in enumerate(zip(sorted(words), profile["labels"], strict=True)):
        require(bytes(w).hex() == label["word"] and sorted(donors[w]) == label["donors"]
                and sorted(ends[w]) == label["sinks"], "moved members")
        if groups[w] & rejected:
            continue
        kept.append(j)
        colours = {frame[i] for i in donors[w]}
        colours.update(required[i][1] for i in ends[w] if i in required)
        if len(colours) == 1:
            colour = colours.pop()
            values.update({i: colour for i in ends[w]})
        else:
            disputed.append(j)
        counts.update(balanced_classes=1, pairs=len(donors[w])*len(ends[w]), ambiguous=len(donors[w]) > 1)
    full = all(values.get(i) == b for i, (_, b) in required.items())
    require(profile["retained"] == kept and profile["disputed"] == disputed
            and sorted(values.items()) == [tuple(p) for p in profile["resolved"]]
            and profile["complete"] == full, "nonconstant or closed-out reading")
    counts.update(excluded=len(rejected), resolved=len(values), sufficient=full)


def verify_member(q, row, candidate, output, counts):
    frame = bytes.fromhex(q["before"])
    changes = dict(candidate["changes"])
    require(len(changes) == len(candidate["changes"])
            and all(0 <= site < len(frame) and 0 <= value < 256 for site, value in changes.items()),
            "invalid effect")
    votes, opponent, supported = [], [], []
    for (x, y, a, b), rival, key in zip(q["target"], row["rival"], candidate["members"], strict=True):
        i = x+y*q["extent"][1]
        require(frame[i] == a and a != b, "changed goal precondition")
        observed = changes.get(i, -1)
        pair = [b, observed, -1 if rival is None else rival]
        mark = (0 if observed < 0 else 3 if b == observed else 6)+(0 if rival is None else 1 if b == rival else 2)
        require(output["members"]["inputs"][key] == pair and output["members"]["codes"][key] == str(mark),
                "invalid preimage")
        votes.append(observed == b)
        supported.append(rival is not None and rival != b)
        opponent.append(rival == b)
    expected = ("5" if all(supported) else "1") if all(votes) else "0" if any(votes) else "2"
    k = candidate["fold"]
    require(output["closure"]["queries"][k] == [len(votes), sum(votes), int(all(supported))]
            and candidate["code"] == output["closure"]["symbols"][k] == expected,
            "folded target not verified")
    counts.update(full=all(votes), distinct=expected == "5", opposed=any(opponent))


def decision(row, issue, plan, scope):
    require(issue["readings"] == stamp(row) and issue["prior"] == stamp(plan)
            and all(row[k] == issue[k] for k in ("game", "step", "prefix", "target", "previous"))
            and set(issue["arms"]) == set(freeze.ARMS), "altered control question")
    groups = defaultdict(list)
    for arm in freeze.ARMS:
        allowed = {"retained": (), "current": ("current",), "origins": ("origins", "current")}
        options = []
        for j, c in enumerate(row["candidates"]):
            if c["code"] not in ("5", "1") or (arm == "certain" and c["code"] != "5"):
                continue
            if arm in allowed and c["kind"] not in allowed[arm]:
                continue
            if c["eligible"] or (arm == "challenge" and c["kind"] == "transport"):
                options.append((not c["eligible"], c["priority"], j))
        chosen = min(options)[2] if options else None
        require(issue["arms"][arm] == chosen, "unsupported or skipped intervention")
        if chosen is None:
            continue
        offer = row["menu"][row["candidates"][chosen]["index"]]
        groups[tuple(offer["command"])].append(arm)
    present = {tuple(b["command"]) for b in plan["branches"]}
    expected = [dict(command=list(c), reused=c in present, roles=roles) for c, roles in sorted(groups.items())]
    require(expected == issue["branches"], "missing or unsolicited official branch")
    for b in expected:
        if not b["reused"]:
            scope[issue["game"]] += 1


def verify(args):
    folder = args.output
    seal = guard(folder)
    require(seal["models"] == digest(args.direct/"signed.json")
            and seal["registration"] == digest(args.points/"registered.json"), "mixed model commitments")
    rebuilt, inputs, totals = proofs.build(args)
    proof = read(folder/"proof.json")
    require(stamp(inputs) == stamp(proof["origins"]["inputs"])
            and proof["origins"]["codes"] == [freeze.classes.class_code(x) for x in inputs],
            "different class table")
    examples = Counter()
    scope, atoms, metrics = Counter(), {}, Counter()
    stream = zip(contacts.openings(args.public, args.frozen), contacts.public_points(args.points),
                 records(args.frozen/"agenda.jsonl.gz"), records(folder/"readings.jsonl.gz"),
                 records(folder/"agenda.jsonl.gz"), rebuilt, strict=True)
    for (q, ledger, fixed), ticket, plan, data, issue, entry in stream:
        points, costs = terms.generate(q, fixed, ledger)
        require(ticket["costs"] == costs and stamp(points) == stamp(ticket["points"])
                and ticket["prior"] == entry["previous"], "moved contact conditions")
        by_step = {e.step: e for e in ledger.examples}
        frame = bytes.fromhex(q["before"])
        required = terms.requested(q).required
        for offer in data["menu"]:
            for profile in offer["profiles"]:
                events = [by_step[k] for k in profile["sources"]]
                require(all(q["segment"] < e.step < q["step"] and list(e.command) == offer["command"]
                            and e.menu == tuple(sorted(q["menu"])) for e in events), "illegal evidence")
                origin(profile, events, frame, required, examples)
        for candidate in data["candidates"]:
            verify_member(q, data, candidate, proof, metrics)
        decision(data, issue, plan, scope)
        freeze.measure(q, ticket, entry, proof["origins"]["codes"], atoms, totals)
    rebuilt_folds = freeze.preimages(rebuilt, proof["members"])
    require(stamp(list(atoms)) == stamp(proof["members"]["inputs"])
            and stamp(rebuilt_folds) == stamp(proof["closure"]["queries"]), "extra or missing proof arguments")
    for entry, plan, issue in zip(rebuilt, records(args.frozen/"agenda.jsonl.gz"), records(folder/"agenda.jsonl.gz"),
                                  strict=True):
        expected = freeze.choose(entry, plan, proof["closure"], totals)
        require(stamp(expected) == stamp(issue), "lost support, conflict, or prior binding")
    require(totals == seal["costs"] and sum(scope.values()) == totals["sessions"], "different intervention budget")
    result = dict(frozen=digest(folder/"frozen.json"), source=sources(), scope=scope, counts=totals,
                  coverage=metrics, origins=examples)
    save(args.verified, result)
    print(digest(args.verified), scope, examples, metrics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("public", "frozen", "points", "direct", "reverse", "output", "verified"):
        parser.add_argument(key, type=Path)
    verify(parser.parse_args())

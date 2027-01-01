"""Check fixed-site competitors before opening each payment. No control authority."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench import v22_inverse_reads as inv
from tests.bench.v22_inverse_public import record


def models(code):
    """Independent enumeration over representatives, including the demanded query."""
    yes = 1
    no = 0
    for i in range(4):
        role = (code & 3) if not i else i if code & (1 << (i+1)) else 0
        if role & 1:
            yes |= 1 << i
        if role & 2:
            no |= 1 << i
    candidates = [w for w in range(16) if w & yes == yes and not w & no]
    return bool(candidates), 1 in candidates


def native_basis(path):
    lines = path.read_text().splitlines()
    require(len(lines) == 33 and lines[0].startswith("gap "), "missing site table")
    table = {}
    for code, line in enumerate(lines[1:]):
        broad, singleton = models(code)
        require(line.split() == ["site", str(code), str(int(broad)), str(int(singleton))],
                "incorrect native competitor")
        table[code] = broad, singleton
    return table


def extension(positive, negative, query, table):
    # The query contributes its own bit. For each of the other three
    # nonempty incidence types retain existence, not multiplicity.
    bit = 1 << query
    code = int(bool(positive & bit)) + 2*bool(negative & bit)
    code += 4*bool(positive & ~negative & ~bit)
    code += 8*bool(negative & ~positive & ~bit)
    code += 16*bool(positive & negative & ~bit)
    possible, singleton = table[code]
    # Count on the original domain; a compressed class may have many sites.
    least = positive | bit
    bad = negative & least
    require(possible == (not bad) and singleton == (not bad and least == bit),
            "changed extension under compression")
    return code, least.bit_count() if possible else None, next(inv.indices(bad), None)


def freeze(history, frame, command, targets, table):
    packet = history.freeze(command, frame, targets) if targets else None
    groups = {}
    bases, proposals, codes = [], [], []
    rows = history.rows.get(tuple(command), ())
    if packet is not None:
        for a in packet["answers"]:
            if not a["rechecked"]:
                continue
            require(a["reason"] == "restore", "wrong eligibility")
            key = old, target = a["prior"], a["target"]
            if key not in groups:
                positive = negative = 0
                for r in rows:
                    support = r.before.role(old)
                    yes = support & r.after.role(target)
                    no = support & r.after.role(old)
                    require((yes | no) == support, "unmodelled third role")
                    positive |= yes
                    negative |= no
                require(positive and negative, "missing original split")
                bases.append(dict(prior=old, target=target, yes=list(map(frame.site, inv.indices(positive))),
                                  no=list(map(frame.site, inv.indices(negative)))))
                groups[key] = len(bases), positive, negative
            index, positive, negative = groups[key]
            site = a["site"]
            code, size, bad = extension(positive, negative, frame.at(site), table)
            codes.append(code)
            proposals.append(dict(basis=index, site=site, possible=size is not None, singleton=size == 1,
                                  minimum=size, conflict=None if bad is None else frame.site(bad)))
    return packet, codes, dict(bases=bases, proposals=proposals,
                               teachers=[r.event for r in rows] if groups else [])


def payment(plan, row, targets, prior, after, close):
    offered = dict(targets)
    alternatives = {p["site"]: p for p in plan["proposals"]}
    stats = Counter(events=1, issued=len(offered), compared=len(row["facts"]), trials=len(alternatives))
    seen = set()
    for f in row["facts"]:
        n, actual = f["site"], f["actual"]
        p, old, _, strict = f["values"]
        trial = alternatives.get(n)
        require(all(type(x) is int for x in [n, actual, *f["values"]]) and
                n in offered and n not in seen and offered[n] == old and prior.pixels[n-1] == p
                and close["continuous"] and after.pixels[n-1] == actual
                and strict == (p if trial else old) and f["purpose"] == "terminal" and f["method"],
                "unbound payment or restoration")
        seen.add(n)
        votes = dict(offered=old, strict=strict,
                     fixed=old if trial and trial["possible"] else strict,
                     singleton=old if trial and trial["singleton"] else strict)
        for label, v in votes.items():
            stats[label+"_correct"] += int(v == actual)
            if v != old:
                status = "gain" if v == actual else "loss" if old == actual else "both_wrong"
                stats[label+"_"+status] += 1
            if v != strict and label != "offered":
                status = "prevented" if v == actual else "sacrificed" if strict == actual else "both_wrong_veto"
                stats[label+"_"+status] += 1
    if "unpaid" in close:
        require(sorted(set(offered)-seen) == close["unpaid"], "changed unknown population")
    stats["unresolved"] = len(offered)-len(seen)
    stats["unknown_trials"] = len(set(alternatives)-seen)
    for label in ("offered", "strict", "singleton", "fixed"):
        stats[label+"_all"] = int(bool(seen) and stats[label+"_correct"] == len(seen))
    return stats


def evaluate(source, paid, checked, table, sink):
    frame = history = None
    events, totals, used = set(), Counter(), Counter()
    games, commands, costs, first = defaultdict(Counter), defaultdict(Counter), Counter(), Counter()
    for src in source:
        if src["op"] == "start":
            frame, history = inv.Picture(src["frame"]), inv.Reads()
            continue
        cmd, targets = src["command"], src["targets"]
        require(src["op"] == "issue" and frame is not None and
                (inv.legal(cmd) or (cmd == [7, -1, -1] and not targets)), "unbound request")
        packet, codes, plan = freeze(history, frame, cmd, targets, table)
        frozen = dict(step=len(events)+1, command=cmd, **plan)
        require(digest(next(checked)) == digest(frozen), "different Julia competitors or teaching sources")
        used.update(codes)
        costs.update(str(p["minimum"]) for p in plan["proposals"])
        # Both implementations have already committed. The only access to
        # the current payment, its group and the next pixels starts here.
        close, row = next(source), next(paid)
        event = close["event"]
        require(close["op"] == "close" and event not in events and event == row["event"]
                and row["command"] == cmd and close["continuous"] is (row["boundary"] == "continuous")
                and digest(row["packet"]) == digest(packet), "changed source, payment or original order")
        events.add(event)
        after = inv.Picture(close["frame"])
        counts = payment(plan, row, targets, frame, after, close)
        for bucket in (totals, games[row["game"]], commands[cmd[0]]):
            bucket.update(counts)
        if row["first"]:
            first.update(counts)
        record(sink, event=event, game=row["game"], codes=codes, counts=counts,
               packet=packet and packet["seal"], **frozen)
        if close["continuous"]:
            history.observe(cmd, event, frame, after)
        else:
            history = inv.Reads()
        frame = after
    require(games and next(paid, None) is None and next(checked, None) is None, "unconsumed data")
    largest = max(games, key=lambda g: games[g]["fixed_gain"]-games[g]["fixed_loss"])
    other = totals.copy()
    other.subtract(games[largest])
    return dict(totals=totals, games=dict(games), commands=dict(commands), first=first,
                minimum=costs, codes=used, largest=largest, without_largest=other)


def verify_plan(study, frozen, registration):
    observed, launch = study["observed"], frozen["launch"]
    require(registration and registration == study["parent"] == frozen["registration"]
            and observed["registration"] == launch["parent"] and observed["public50_exists"] is False
            and launch["budget"] == 50 and observed["time_ns"] < launch["started_ns"]
            and study["registered_ns"] < launch["started_ns"], "wrong parent or late competing models")


def review(parent, seal, answers, native, output, *, plan=None, commitment=None):
    manifest = parent/"summary.json"
    require(file_digest(manifest) == seal and not output.resolve().is_relative_to(ROOT), "wrong seal or output")
    index = json.loads(manifest.read_bytes())
    files = index["outputs"]
    archived = "receipts.jsonl.gz" in files
    measured = "receipts.jsonl.gz" if archived else "rows.jsonl.gz"
    expected = {"native.jsonl.gz", measured}
    if not archived:
        require(index["native_check"] is True and index["authority"] is False, "unverified parent")
        expected.add("frozen.json")
    require(set(files) == expected, "unexpected parent inputs")
    pinned = {parent/k: v for k, v in files.items()}
    pinned.update({manifest: seal, answers: file_digest(answers), native: file_digest(native)})
    require((plan is None) == (commitment is None), "missing study plan or seal")
    if plan is not None:
        require(not archived and file_digest(plan) == commitment, "detached site study")
        pinned[plan] = commitment
        verify_plan(json.loads(plan.read_bytes()), json.loads((parent/"frozen.json").read_bytes()),
                    index["registration"])
    require(all(file_digest(p) == v for p, v in pinned.items()), "changed parent files")
    table = native_basis(native)
    output.mkdir(parents=True, exist_ok=False)
    trace = output/"decisions.jsonl.gz"
    with ExitStack() as stack:
        def rows(name):
            return iter(map(json.loads, stack.enter_context(gzip.open(parent/name))))
        result = evaluate(rows("native.jsonl.gz"), rows(measured),
                          iter(map(json.loads, stack.enter_context(answers.open("rb")))),
                          table, stack.enter_context(gzip.open(trace, "xt")))
    require(all(file_digest(p) == v for p, v in pinned.items()), "input changed during review")
    for source, check in (("events", "events"), ("proposed" if archived else "issued", "issued"),
                          ("compared", "compared"), ("offered_correct", "offered_correct"),
                          ("rechecked_correct", "strict_correct")):
        require(index["totals"][source] == result["totals"][check], "different measured cohort")
    result.update(parent=seal, answers=pinned[answers], native=pinned[native], trace=file_digest(trace),
                  registration=commitment,
                  authority=False, formal_acceptance=False, partial=index.get("partial", False),
                  code={p.name: file_digest(p) for p in [Path(__file__), Path(__file__).with_suffix(".jl"),
                        Path(__file__).with_name("v22_site_factors.g")]})
    save(output/"summary.json", result)
    print(result["totals"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "seal", "answers", "native", "output"):
        cli.add_argument(name, type=str if name == "seal" else Path)
    cli.add_argument("--plan", type=Path)
    cli.add_argument("--commitment")
    review(**vars(cli.parse_args()))

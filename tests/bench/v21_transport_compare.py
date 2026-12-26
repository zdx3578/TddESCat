"""Compare two native signed streams with held-out predictions and full public windows."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import sha256
import gzip
import json
from pathlib import Path

from scripts.v21_action_category import verify_category
from scripts.v21_dimension_program import encode, require
from scripts.v21_process_audit import path
from scripts.v21_transport_audit import TransportAudit, contract
from tests.bench.v21_rebound_check import score
from tests.bench.v21_unseen_protocol import Issue, RESET, digest, events


def extract(row, game, prior, issued):
    require((row["game"], row["number"], tuple(row["command"])) == (game, issued.step, issued.command)
            and row["shape"] == [prior.height, prior.width]
            and bytes.fromhex(row["screen"]) == b"".join(prior.image[i::prior.width] for i in range(prior.width)),
            "unmatched ticket or input")
    ticket = row["ticket"]
    prediction = ticket["forecast"]
    require(tuple(prediction["command"]) == issued.command, "wrong signed command")
    net = set()
    for phase, x, y, a, b in prediction["edits"]:
        if phase == 0:
            k = y*prior.width+x
            require(0 <= x < prior.width and 0 <= y < prior.height and prior.image[k] == a != b
                    and 0 <= b < 256, "invalid command outcome")
            net.add((k, b))
    require(len(net) == len(dict(net)) == prediction["predicted"], "overlapping declarations")
    return ticket, net


def check_dispatch(before, after, expected, game, prior, issued, review, category, protocols,
                   mapping, *, reference):
    old, original = extract(next(before), game, prior, issued)
    ticket, proposed = extract(next(after), game, prior, issued)
    protocols.add((old["version"], ticket["version"]))
    require(0 < old["version"] < ticket["version"] and ticket["version"] >= 48 and
            ticket["category"] and ticket["category"]["version"] == 2, "missing native commitment")
    category.update(verify_category(ticket["category"]))
    review.prepare(ticket, game, str(prior.step), prior.image, prior.width, prior.menu, issued.command)
    proof = ticket["transport"]
    additions = {(y*prior.width+x, b) for x, y, _, b in proof["extra"]} if proof else set()
    if reference is not None:
        ledger = next(reference)
        require((game, issued.step, issued.command, original) ==
                (ledger["game"], ledger["step"], tuple(ledger["command"]), set(map(tuple, ledger["local"]))),
                "held-out source changed")
        if expected:
            chosen = [p for p in ledger["extensions"] if p["guard"]]
            require((original | {tuple(e) for p in chosen for e in p["proposal"]}) == proposed
                    and len(chosen) == (len(proof["items"]) if proof else 0), "different deployed effect")
            if proof:
                require(all(p["guard"] == proof["guard"] and p["parameter"] == proof["program"]
                            and p["reader"] == int(proof["source"]) for p in chosen), "different CAP source")
    require(not additions & original and proposed == original | additions, "unrelated endpoint change")
    require(old["forecast"]["confirmed"] == ticket["forecast"]["confirmed"] and
            old["forecast"]["expects_empty"] == ticket["forecast"]["expects_empty"],
            "lost confirmed write or hold")
    mapping.update(encode([game, issued.step, sorted(original), sorted(proposed), proof]).encode())
    return old, ticket, original, proposed


def ordered(ticket, windows):
    record = ticket["generation"]["ordered"]
    answers = [sorted(w) for w in record["windows"]]
    actual = {(index, *row) for index, window in enumerate(windows) for row in window}
    forecast = {(index, *row) for index, window in enumerate(answers) for row in window}
    return Counter(windows=len(windows), window_count_correct=int(record["count"] == len(windows)),
                   answered=int(bool(answers)), perfect=int(windows == answers),
                   edits=len(actual), claims=len(forecast), hits=len(actual & forecast))


def one(stream, before, after, reference, stats, category, protocols, mapping, samples, expected):
    review = TransportAudit()
    prior = None
    game = stream.name.split(".")[0]
    for item in events(stream):
        if isinstance(item, Issue):
            issued = item
            if issued.command != RESET:
                frozen = check_dispatch(before, after, expected, game, prior, issued, review, category, protocols,
                                        mapping, reference=reference)
            continue
        if issued.command == RESET:
            review.previous = None
        else:
            old, ticket, original, proposed = frozen
            proof = ticket["transport"]
            review.observe(issued.command, str(prior.step), str(item.step), prior.image, item.aligned)
            groups = ("all", game, "action"+str(issued.command[0]))
            if not item.aligned:
                for section in groups:
                    stats[section]["boundary"].update(unknown=1, offers=int(proof is not None))
            else:
                actual = {(i, v) for i, (u, v) in enumerate(zip(prior.image, item.image, strict=True)) if u != v}
                size = len(item.image)
                frames = [item.pixels[i:i+size] for i in range(0, len(item.pixels), size)]
                windows = path(prior.image, frames, item.width)
                summaries = dict(before=score(actual, original, original), after=score(actual, original, proposed),
                                 before_order=ordered(old, windows), after_order=ordered(ticket, windows))
                if proof:
                    correct = [all(item.image[y*item.width+x] == b for x, y, _, b in v["changes"])
                               for v in proof["items"]]
                    summaries["local_program"] = Counter(applied=len(correct), complete=sum(correct))
                    samples.append(dict(game=game, number=issued.step, command=issued.command,
                                        program=proof, matched=correct, result=summaries["after"]))
                for section in groups:
                    for name, totals in summaries.items():
                        stats[section][name].update(totals)
        prior = item


def compare(root, previous, current, directory, *, reference=None, expected=True):
    directory.mkdir()
    stats, category = defaultdict(lambda: defaultdict(Counter)), Counter()
    mapping, protocols, samples = sha256(), set(), []
    with ExitStack() as stack:
        def read(p):
            return map(json.loads, stack.enter_context(gzip.open(p)))
        a, b = read(previous), read(current)
        c = read(reference) if reference else None
        for stream in sorted(root.glob("*.jsonl.gz")):
            one(stream, a, b, c, stats, category, protocols, mapping, samples, expected)
        require(next(a, None) is None and next(b, None) is None and (c is None or next(c, None) is None),
                "unconsumed dispatch")
    require(len(protocols) == 1 and stats["all"]["after"]["steps"], "mixed command protocol")
    result = dict(protocols=next(iter(protocols)), runtime=contract(), category=category,
                  prior=digest(previous), issued=digest(current), reference=digest(reference) if reference else None,
                  certified=bool(expected and reference), mapping=mapping.hexdigest(), groups=stats)
    (directory/"scores.json").write_text(encode(result)+"\n")
    (directory/"applications.jsonl").write_text("".join(encode(x)+"\n" for x in samples))
    print(encode(stats["all"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "previous", "current", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    compare(args.source, args.previous, args.current, args.output, reference=args.reference)

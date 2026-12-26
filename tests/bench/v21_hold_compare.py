"""Score newly asserted holds, keeping actual motion and abstention separate."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_action_category import require, verify_category
from scripts.v21_dimension_program import encode
from scripts.v21_hold_audit import HoldAudit
from scripts.v21_process_audit import path
from tests.bench.v21_rebound_check import score
from tests.bench.v21_transport_compare import extract, ordered
from tests.bench.v21_unseen_protocol import Issue, RESET, digest, events


def freeze(rows, game, prior, issue, holds, tally):
    (old, original), (new, proposal) = [extract(next(stream), game, prior, issue) for stream in rows]
    require((old["version"], new["version"]) == (49, 50) and new["category"], "wrong protocol")
    tally.update(verify_category(new["category"]))
    holds.prepare(new, prior.image, prior.width, prior.menu, issue.command)
    require(original == proposal and all(old[k] == new[k] for k in ("registration", "transport", "information")),
            "modified endpoint or unrelated condition")
    f0, f1 = old["forecast"], new["forecast"]
    g0, g1 = old["generation"], new["generation"]
    proof = new["holding"]
    if proof is None:
        require(f0 == f1 and g0 == g1 and old["reads"] == new["reads"], "unattributed difference")
    else:
        seed = g0["ordered"]
        extra = set(proof["sources"] + proof["seed"])
        require(seed["status"] == "uncertain" and not seed["windows"] and not f0["expects_empty"]
                and seed["count"] == proof["count"] and seed["sources"] == proof["seed"]
                and dict(f0, expects_empty=True, reads=sorted(set(f0["reads"]) | extra)) == f1
                and dict(g0, ordered=g1["ordered"]) == g1
                and set(new["reads"]) == set(old["reads"]) | extra, "did not extend exactly the disputed cell")
    return old, new, proposal


def scan(stream, rows, tally, groups, samples, signature):
    game = stream.name.split(".")[0]
    holds = HoldAudit()
    prior = None
    for reply in events(stream):
        if isinstance(reply, Issue):
            issue = reply
            if issue.command != RESET:
                old, new, proposal = freeze(rows, game, prior, issue, holds, tally)
            continue
        clear = prior is not None and (prior.current[1] != reply.current[1]
                                      or (prior.width, prior.height) != (reply.width, reply.height))
        if not reply.aligned:
            holds.restart(clear=clear)
        if issue.command == RESET:
            prior = reply
            continue
        proof = new["holding"]
        offered = proof is not None
        scopes = ("all", game, f"action{issue.command[0]}")
        if not reply.aligned:
            for key in scopes:
                groups[key]["boundary"].update(unknown=1, offers=int(offered))
            prior = reply
            continue
        size = len(prior.image)
        images = [reply.pixels[i:i+size] for i in range(0, len(reply.pixels), size)]
        windows = path(prior.image, images, prior.width)
        actual = {(k, b) for k, (a, b) in enumerate(zip(prior.image, reply.image, strict=True)) if a != b}
        before, after = ordered(old, windows), ordered(new, windows)
        state = old["generation"]["ordered"]
        stationary = all(not w for w in windows)
        uncertain = state["status"] == "uncertain"
        gained = after["perfect"] - before["perfect"]
        require(0 <= gained <= int(offered), "changed a prior process answer")
        result = Counter(uncertain=int(uncertain), stationary=int(stationary),
                         stationary_uncertain=int(stationary and uncertain), committed=int(offered),
                         guarded=int(offered and proof["mask"] != 0),
                         answered_wrong=int(offered)-gained, gained=gained,
                         duration_error=int(offered and len(images) != proof["count"]),
                         motion=int(offered and not stationary),
                         full_recovery=int(offered and not stationary and not actual),
                         wrong_endpoint=int(offered and bool(actual)))
        for key in scopes:
            for name, counts in (("endpoint", score(actual, proposal, proposal)),
                                 ("before", before), ("after", after), ("holds", result)):
                groups[key][name].update(counts)
        signature.update(encode([game, issue.step, sorted(proposal), before, after, result]).encode())
        if offered:
            samples.append(dict(game=game, step=issue.step, command=issue.command, expected=proof["count"],
                                actual=len(images), mask=proof["mask"], support=proof["support"],
                                comparisons=len(proof["sources"]), changes=len(actual),
                                first_motion=next((i for i, w in enumerate(windows, 1) if w), None),
                                perfect=bool(gained)))
        holds.observe(str(issue.step), prior.image, prior.width, prior.menu, issue.command, images)
        prior = reply


def compare(source, previous, current, output):
    output.mkdir()
    groups = defaultdict(lambda: defaultdict(Counter))
    samples = []
    signature = sha256()
    tally = Counter()
    inputs = [source] if source.is_file() else sorted(source.glob("*.jsonl.gz"))
    require(inputs, "empty receipt collection")
    with gzip.open(previous) as a, gzip.open(current) as b:
        rows = (map(json.loads, a), map(json.loads, b))
        for stream in inputs:
            scan(stream, rows, tally, groups, samples, signature)
        require(all(next(r, None) is None for r in rows), "trailing tickets")
    result = dict(versions=[49, 50], groups=groups, category=tally, mapping=signature.hexdigest(),
                  prior=digest(previous), issued=digest(current), sources={p.name: digest(p) for p in inputs})
    (output/"scores.json").write_text(encode(result)+"\n")
    (output/"applications.jsonl").write_text("".join(encode(s)+"\n" for s in samples))
    print(encode(groups["all"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "previous", "current", "output"):
        parser.add_argument(key, type=Path)
    compare(**vars(parser.parse_args()))

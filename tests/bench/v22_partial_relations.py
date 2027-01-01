"""Second, exploratory run. Solve for one missing arrow before reading a public reply."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
from time import perf_counter_ns

from tests.bench.v22_relation_induction import add, equations, follow, subtract
from tests.bench.v22_relation_replay import (BATCHES, BOOK, ROOT, Record, alternatives, archive, continuous,
                                            digest, pack, raw_frame, require, supports, validate_command)

OTHER = json.loads(Path(__file__).with_name("v22_relation_contrasts.json").read_text())
FRESH = "unobserved"


def complete(edges, query, witnesses):
    """All one-edge extensions respecting the previously witnessed equalities.

    Only equality is used. An arbitrary point external to the observed diagram
    therefore has exactly the same effect as any other external point.
    """
    require(query not in dict(edges), "already bound")
    domain = {query}
    for relation in (edges, *(item[0] for item in witnesses)):
        for pair in relation:
            domain.update(pair)
    choices = (*sorted(domain), FRESH)
    remaining = set(range(len(choices)))
    obligations = []
    for other, rules in witnesses:
        peer = dict(other)
        for one, two, _ in rules:
            allowed = []
            for index, result in enumerate(choices):
                table = dict(edges)
                table[query] = result
                maps = table, peer
                for point in domain:
                    left = follow(maps, one, point)
                    right = follow(maps, two, point)
                    if left is not None and right is not None and left != right:
                        break
                else:
                    allowed.append(index)
            remaining.intersection_update(allowed)
            obligations.append(allowed)
    answer = choices[min(remaining)] if len(remaining) == 1 else None
    return dict(answer=None if answer == FRESH else answer, choices=choices,
                feasible=sorted(remaining), obligations=obligations)


def exercised(first, second, law):
    """Did each generator actually change at least one traversed object?"""
    maps = dict(first), dict(second)
    left, right, starts = law
    changed = set()
    for start in starts:
        for word in (left, right):
            point = start
            for index in word:
                target = maps[index][point]
                if point != target:
                    changed.add(index)
                point = target
    return changed == set(left + right)


def informative(edges, competitors):
    participating = []
    for history, laws in competitors:
        tested = tuple(law for law in laws if exercised(edges, history, law))
        if tested:
            participating.append((history, tested))
    return participating


def ask(memory, command, before, event):
    proposals = {}
    if command[0] == 7:
        return proposals
    for color, (form, source) in supports(before).items():
        book = memory.get((command, color, form))
        if not book or book.incompatible:
            continue
        edges = tuple(sorted(book.examples))
        if len(edges) < 2 or len(dict(edges)) != len(edges) or source in dict(edges):
            continue
        shifts = {subtract(end, start) for start, end in edges}
        if not any(any(shift) for shift in shifts):
            continue
        competitors, roots = [], []
        for (cmd, shade, shape), past in memory.items():
            if cmd == command or shade != color or shape != form or past.incompatible:
                continue
            history = tuple(sorted(past.examples))
            if len(history) < 2 or len(dict(history)) != len(history) or all(a == b for a, b in history):
                continue
            laws = equations(edges, history)
            if laws:
                competitors.append((history, laws))
                roots.append((cmd, tuple(past.examples[pair] for pair in history)))
        require(all(at < event for at in book.examples.values()) and
                all(at < event for cmd, evidence in roots for at in evidence), "future evidence")
        solution = complete(edges, source, competitors)
        active = complete(edges, source, informative(edges, competitors))
        proposals[color] = dict(active=active, point=source, form=digest(form), prior=edges, multiple=len(shifts)>1,
                                sources=[book.examples[pair] for pair in edges], peers=competitors,
                                origins=roots, last=add(source, book.last), **solution)
    return proposals


def record(output, memory, before, command, event, name, arm, plans, after, batch):
    right = supports(after)
    for color, (form, source) in supports(before).items():
        actual = right[color][1] if color in right and right[color][0] == form else None
        if color in plans:
            output.write(pack(dict(batch=batch, game=name[:4], event=event, arm=arm,
                                   command=command, frame=digest(before), color=color,
                                   actual=actual if actual is not None else "different_support",
                                   **plans[color])) + "\n")
        if arm == "main":
            memory.setdefault((command, color, form), Record()).observe(source, actual, event)


def contrast(path, sha, prefix, step, issued, original, callback):
    content = path.read_bytes()
    require(hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest() == sha,
            "modified branch")
    with gzip.open(path, "rt") as stream:
        rows = map(json.loads, stream)
        descriptor = next(rows)
        pair = descriptor["value"]
        require(descriptor["kind"] == "pair" and pair["step"] == step and
                tuple(pair["selected"]) == issued and pair["source_receipt"] == original, "different branch")
        observed = {}
        for arm in ("selected", "baseline"):
            for index, (command, expected) in enumerate(prefix):
                item = next(rows)
                check = item["value"]
                require(item["kind"] == "prefix" and check["arm"] == arm and check["index"] == index and
                        check["equal"] and tuple(check["command"]) == command and
                        check["receipt_sha256"] == expected, "branch prefix mismatch")
            item = next(rows)
            require(item["kind"] == "issue" and item["value"]["arm"] == arm and
                    item["value"]["command"] == pair[arm], "branch command")
            plans = callback(tuple(pair[arm])) if arm == "baseline" else None
            receipt = next(rows)
            require(receipt["kind"] == "receipt" and receipt["value"]["arm"] == arm, "branch receipt")
            observed[arm] = receipt["value"]["value"]
        result = next(rows)
        require(result["kind"] == "contrast" and result["value"]["status"] == "comparable"
                and next(rows, None) is None and digest(pack(observed["selected"]).encode()) == original,
                "unmatched contrast")
        for arm in observed:
            require(digest(pack(observed[arm]).encode()) == result["value"]["arms"][arm]["receipt_sha256"],
                    "branch digest")
        return tuple(pair["baseline"]), plans, observed["baseline"]


def run_file(batch, name, output, seal, stats, inputs):
    source, sha = archive(batch, name, inputs)
    iterator = iter(())
    if batch == "third":
        iterator = alternatives(archive("interventions", name, inputs)[0], sha)
    pending = next(iterator, None)
    group = "contrast-" + batch
    extras = OTHER.get(group, {}).get("files", {})
    memory, prefix, step = {}, [], 0
    with gzip.open(source, "rt") as stream:
        rows = map(json.loads, stream)
        for item in rows:
            if item["kind"] == "window":
                continue
            if item["kind"] == "reset":
                opened = next(rows)
                require(opened["kind"] == "receipt" and next(rows)["kind"] == "settlement", "opening")
                prior = opened["value"]
                before = raw_frame(prior["frame"][-1])
                prefix.append(((0, -1, -1), digest(pack(prior).encode())))
                memory.clear()
                continue
            step += 1
            require(item["kind"] == "dispatch" and item["number"] == step, "order")
            issued = tuple(item["value"]["action"])

            def prepare(command):
                validate_command(prior, command)
                result = ask(memory, command, before, step)
                seal.update(pack([batch, name, step, digest(before), command, result]).encode())
                return result

            proposals = prepare(issued)
            stats["main"] += 1
            if pending and pending[0]["step"] == step:
                agenda, matched = pending
                other = tuple(agenda["baseline"])
                require(tuple(agenda["action"]) == issued and other != issued, "wrong pair")
                plans = prepare(other)
                branch = next(iterator)
                stats["fork"] += 1
                if branch["kind"] == "intervention":
                    require(branch["step"] == step and branch["prefix_receipts"] == len(prefix) < matched
                            and tuple(branch["baseline"]) == other and
                            branch["header"]["action_input"] == validate_command(prior, other), "prefix")
                    if continuous(prior, branch["header"], other):
                        record(output, memory, before, other, step, name, "fork", plans,
                               raw_frame(branch["frame"][-1]), batch)
                pending = next(iterator, None)

            receipt = next(rows)
            payment = next(rows)
            current = receipt["value"]
            require(receipt["kind"] == "receipt" and receipt["number"] == step == payment["number"] and
                    payment["kind"] == "settlement" and current["action_input"] == validate_command(prior, issued),
                    "bad primary receipt")
            current_hash = digest(pack(current).encode())
            label = name.split(".")[0] + "-" + str(step).zfill(2) + ".jsonl.gz"
            if label in extras:
                folder = inputs / group if inputs else ROOT / OTHER[group]["directory"]
                other, plans, observed = contrast(folder / label, extras[label], prefix, step, issued,
                                                  current_hash, prepare)
                require(continuous(prior, observed, other) and other != issued and
                        validate_command(prior, other) == observed["action_input"], "unaligned side")
                record(output, memory, before, other, step, name, "contrast", plans,
                       raw_frame(observed["frame"][-1]), batch)
                stats["contrast"] += 1
            after = raw_frame(current["frame"][-1])
            if continuous(prior, current, issued):
                record(output, memory, before, issued, step, name, "main", proposals, after, batch)
            else:
                memory.clear()
            prior, before = current, after
            prefix.append((issued, current_hash))
    require(pending is None, "incomplete forks")
    equations.cache_clear()
    supports.cache_clear()


def run(batch, directory, inputs=None):
    seal, stats = hashlib.sha256(), Counter()
    started = perf_counter_ns()
    directory.mkdir(exist_ok=True, parents=True)
    path = directory / (batch + ".partial")
    with path.open("x") as stream:
        for name in sorted(BOOK[batch]["files"]):
            run_file(batch, name, stream, seal, stats, inputs)
    require(stats["contrast"] == len(OTHER.get("contrast-" + batch, {}).get("files", {})), "missing archive")
    summary = dict(batch=batch, seal=seal.hexdigest(), ledger=digest(path.read_bytes()), stats=stats,
                   program=digest(Path(__file__).read_bytes()), elapsed_ns=perf_counter_ns() - started)
    with (directory / (batch + ".partial.json")).open("x") as writer:
        print(pack(summary), file=writer)
    print(pack(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", choices=BATCHES)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    run(args.batch, args.folder, args.inputs)

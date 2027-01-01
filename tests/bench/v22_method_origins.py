"""Read-only diagnosis of derivations and evidence roots in a sealed trial.

The registered score is never recomputed with a weakened admission rule.
Equal typed templates, independent proofs and different input occurrences
are deliberately three separate counts. Losing all recorded proofs does
not tell us what a new search would return.
"""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v22_blind_review as b
from tests.bench.v21_unseen_protocol import require, save, digest


def shape(expr):
    if expr[0] == "lit":
        return ("lit",)
    if expr[0] == "get":
        return tuple(expr)
    return (expr[0], *(shape(x) for x in expr[1:]))


def schema(program):
    return tuple(shape(term) for term in program)


def generalization(left, right):
    """Recover shared literal parameters independently of the generator."""
    require(schema(left) == schema(right), "incompatible typed derivations")
    names = {}

    def merge(a, c):
        if a == c:
            return a
        if a[0] == "lit":
            pair = (a[1], c[1])
            if pair not in names:
                names[pair] = len(names)
            return ["bind", names[pair]]
        return [a[0], *(merge(x, y) for x, y in zip(a[1:], c[1:], strict=True))]

    terms = [merge(x, y) for x, y in zip(left, right, strict=True)]
    return terms if names else None


def typed(method):
    return b.sha([method["detailed"], method["template"]])


def dependencies(attempt, book, training, first):
    """Check *every* possible derivation, including the unselected ones."""
    plan = book.plan["learn"][attempt["plan"]]
    roots = {book.events[i] for i in plan["evidence"]}
    target = attempt["input"]
    mids = attempt["alternatives"]
    require(mids and attempt["method"] in mids, "missing derivation")
    methods = [book.methods[m] for m in mids]
    keys = sorted({typed(z) for z in methods})
    involved = set().union(*(book.roots[m] for m in mids))
    common = set.intersection(*(set(z["parents"][:2]) for z in methods))
    common_inputs = set.intersection(*(book.roots[m] for m in mids))
    separate = (
        attempt["fresh"]
        and first
        and target not in roots | involved
        and not roots & involved
        and not training & (roots | involved | {target})
        and all(z["distinct"] and not z["old"] for z in methods)
    )
    return dict(
        attempt,
        signatures=keys,
        coupled_programs=len(plan["paths"]),
        shared_parents=sorted(common),
        shared_inputs=sorted(common_inputs),
        training=sorted(roots),
        sources=sorted(involved),
        separate=separate,
    )


class Pairing:
    """Reconstruct the chronological example table and the first blocker
    for reusing a generated program as a new parent."""

    def __init__(self):
        self.active = {}
        self.tables = defaultdict(dict)
        self.counts = Counter()
        self.omitted = defaultdict(dict)
        self.omission_counts = Counter()
        self.witnesses = {}
        self.proofs = {}
        self.parents = {}
        self.jobs = []

    def retire(self, pid):
        if pid not in self.proofs:
            return set()
        removed = {pid}
        retired = set()
        for mid, method in list(self.active.items()):
            if removed.intersection(method["parents"]):
                retired.add(mid)
                removed.add(mid)
                del self.active[mid]
        for proof, p in list(self.proofs.items()):
            if proof in removed or p["via"] in retired:
                table = self.tables[p["key"]]
                if table.get(p["site"]) == proof:
                    del table[p["site"]]
                self.omitted[p["key"]].pop(proof, None)
                del self.proofs[proof]
        return retired

    def teach(self, example, detailed):
        key = (detailed, schema(example["program"]))
        pid = example["id"]
        via = example["via"]
        require(
            pid not in self.proofs and (not via or via in self.active),
            "stale paid example",
        )
        expected = {example["site"]}
        if via:
            expected.update(self.active[via]["sources"])
        require(sorted(expected) == example["sources"], "lost example ancestry")
        self.proofs[pid] = dict(example, key=key)
        self.parents[pid] = dict(example, detailed=detailed)
        table = self.tables[key]
        generated = {}
        events = []
        for older in table.values():
            left = self.proofs[older]
            common = sorted(expected.intersection(left["sources"]))
            ancestry = [m for m in [via, left["via"]] if m]
            parents = [older, pid] + ancestry
            if common:
                reason = "overlap"
            else:
                template = generalization(left["program"], example["program"])
                if template is None:
                    reason = "no_parameter"
                else:
                    mid = b.sha([parents, template])
                    method = dict(
                        id=mid,
                        created=example["event"],
                        detailed=detailed,
                        depth=1
                        + max((self.active[m]["depth"] for m in ancestry), default=0),
                        template=template,
                        parents=parents,
                        sources=sorted(expected.union(left["sources"])),
                    )
                    self.active[mid] = generated[mid] = method
                    reason = "created"
            self.counts[("recursive/" if ancestry else "direct/") + reason] += 1
            if ancestry:
                events.append(
                    dict(other=older, parents=parents, shared=common, reason=reason)
                )
        if via:
            self.counts["derived_examples"] += 1
            self.counts["derived_with_peer" if table else "derived_without_peer"] += 1
        if via or events:
            self.jobs.append(
                dict(event=example["event"], via=via, example=pid, pairs=events)
            )
        # Diagnostic only. Fixed-width learner tables keep the first
        # example at a site. Check earlier unselected examples of this
        # type without constructing any new template, forecast or score.
        missing = self.omitted[key]
        for other, left in missing.items():
            if not (via or left["via"]):
                continue
            if not expected.isdisjoint(left["sources"]):
                reason = "overlap"
            elif left["program"] == example["program"]:
                reason = "no_parameter"
            else:
                # Matching schema guarantees that the only differences
                # are literals. This says nothing about future utility.
                reason = "distinct_literals"
            self.omission_counts[reason] += 1
            self.witnesses.setdefault(
                reason, dict(first=other, later=pid, event=example["event"])
            )
        if example["site"] in table:
            missing[pid] = example
        else:
            table[example["site"]] = pid
        return generated

    def settle(self, prior, paid, book):
        settlement = paid["transitions"]["learn"]
        issued = settlement["settlements"]
        records = settlement["learning"]
        demonstrations = {
            x["example"]["id"]: x["example"]
            for x in records
            if x["kind"] == "demonstration"
        }
        generated, retired = {}, {}
        if issued:
            # Input order is first position in the public frame, not JSON key order.
            order = list(dict.fromkeys(str(x) for x in prior.image))
            require(set(order) == set(issued), "unexpected settlement scope")
            for label in order:
                receipt = issued[label]
                for pid in receipt.get("refuted", []):
                    for mid in self.retire(pid):
                        retired[mid] = pid
                pid = receipt["plan"]
                if pid in demonstrations:
                    demo = demonstrations.pop(pid)
                    plan = book.plan["learn"][pid]
                    require(
                        [column[0] for column in plan["programs"]] == demo["program"]
                        and len(plan["paths"]) <= 1,
                        "different source program",
                    )
                    generated.update(self.teach(demo, plan["detailed"]))
        require(
            not demonstrations
            and generated
            == {
                x["method"]["id"]: x["method"]
                for x in records
                if x["kind"] == "generate"
            },
            "reconstructed derivations differ from recorded events",
        )
        require(
            retired
            == {x["method"]: x["by"] for x in records if x["kind"] == "withdraw"},
            "unaccounted dependency withdrawal",
        )


def summarize(audit, attempts, methods):
    grouped = {}
    for mid, method in methods.items():
        k = typed(method)
        g = grouped.setdefault(
            k,
            dict(methods=[], template=method["template"], detailed=method["detailed"]),
        )
        g["methods"].append(mid)
    for g in grouped.values():
        g["shared"] = sorted(
            set.intersection(*(set(methods[m]["parents"][:2]) for m in g["methods"]))
        )
    records = [a for a in attempts if a["separate"]]
    gains = [a for a in records if a["answer"] != a["without"]]
    stats = Counter()
    for a in records:
        stats[a["without"] + "_to_" + a["answer"]] += 1
    per_game = Counter()
    for a in gains:
        per_game[a["game"]] += int(a["answer"] == "right") - int(
            a["without"] == "right"
        )
    first_change = next(iter(gains), None)
    return dict(
        signatures=grouped,
        attempts=len(attempts),
        derivations=Counter(len(a["alternatives"]) for a in attempts),
        program_counts=Counter(a["coupled_programs"] for a in attempts),
        signature_counts=Counter(len(a["signatures"]) for a in attempts),
        disjoint=len(records),
        disjoint_inputs=len({a["input"] for a in records}),
        disjoint_games=len({a["site"] for a in records}),
        changes=dict(stats),
        net_by_game=per_game,
        all_disjoint_signatures=sorted({k for a in records for k in a["signatures"]}),
        single_parent_cuts=sum(bool(a["shared_parents"]) for a in records),
        common_parent=sorted(
            set.intersection(*(set(a["shared_parents"]) for a in records))
        )
        if records
        else [],
        first_change=first_change,
        teaching=audit.counts,
        omitted_pairs=audit.omission_counts,
        omitted_witnesses=audit.witnesses,
        distinct_programs=len(grouped),
    )


def review(folder, review_dir, index, pilot, output):
    spec, records = b.registered(folder)
    frozen = b.read(review_dir / "report.json")
    require(
        frozen["seal"] == b.sha(spec)
        and frozen["spec"] == spec
        and frozen["stages"] == digest(review_dir / "stages.jsonl.gz")
        and frozen["old_index"] == digest(index),
        "detached frozen report",
    )
    training = b.old_inputs(b.specification(spec["stage"]), index, pilot)
    book, ledger = b.Origins(), Pairing()
    seen = set()
    checks = []
    results = defaultdict(b.Balance)
    event = 0
    for slot, log in enumerate(records):
        game = log["game"]
        source = folder / "public" / (game + ".jsonl.gz")
        require(log["raw"] == digest(source), "edited public history")
        n = 0
        for n, prior, reply, packet, paid in b.replay(source, spec, slot, event):
            if n == 1 or not prior.aligned:
                history = b.Baselines()
            event += 1
            d, p = packet["dispatch"], paid["payment"]
            key = b.previous(prior, d["command"])
            fresh = key not in seen
            seen.add(key)
            values = b.forecasts(
                d,
                p,
                prior,
                reply,
                history,
                results,
                game,
                fresh and key not in training,
            )
            k = len(book.targeted)
            book.observe(
                slot + 1, game, event, d, p, key, training, prior, reply, values
            )
            for attempt in book.targeted[k:]:
                record = dependencies(attempt, book, training, fresh)
                checks.append(dict(record, step=n, command=d["command"]))
            ledger.settle(prior, p, book)
        require(n == log["steps"], "incomplete history")
    require(
        frozen["attempts"] == book.targeted
        and frozen["methods"] == book.methods
        and frozen["withdrawn"] == sorted(book.invalid)
        and event == frozen["steps"],
        "changed proof registry",
    )
    require(
        set(ledger.active) == set(book.methods) - book.invalid,
        "different surviving proof set",
    )
    summary = summarize(ledger, checks, book.methods)
    output.mkdir(parents=True, exist_ok=False)
    save(
        output / "evidence.json",
        dict(parents=ledger.parents, jobs=ledger.jobs, uses=checks),
    )
    result = dict(
        registered=frozen["seal"],
        unchanged_report=digest(review_dir / "report.json"),
        review_only=True,
        score=False,
        registered_eligible=len(frozen["eligible"]),
        observed_steps=event,
        evidence=digest(output / "evidence.json"),
        **summary,
    )
    save(output / "report.json", result)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("folder", "review_dir", "index", "pilot", "output"):
        cli.add_argument(name, type=Path)
    answer = review(**vars(cli.parse_args()))
    print({k: v for k, v in answer.items() if k not in ("signatures", "first_change")})

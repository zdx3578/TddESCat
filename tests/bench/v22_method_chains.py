"""Offline reconstruction of paid method ancestry. No SDK, solver or new game actions."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview, Publications
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import independent_ablation, withdrawn_copy
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_binding_controls import BindingControls, delayed_cost
from tests.bench.v22_method_ancestry import Ancestry, answered, demand
from tests.bench.v22_method_review import check as check_methods
from tests.bench.v22_revision_review import legacy_argument, review_revisions
from tests.bench.v22_task_cut import archive


class Direct(Publications):
    """Keep concrete projection search, with no publication of any learned rule."""
    def admit(self, current, event, group, before, settled, site, inputs=None, verdict=None):
        current["checked"] = True


class History:
    def __init__(self, version):
        self.ledger = MethodReview(version)
        self.proofs = Ancestry()
        self.direct = MethodReview(version)
        self.direct.library = Direct(version)
        self.other = None
        self.controls = BindingControls(self.ledger) if version >= 3 else None
        self.deletions = {}
        self.metrics = Counter()
        self.disabled = set()
        self.rebuilt = set()
        self.divergence = {}
        self.gap_parents = {}

    def delete(self, label, record, plan, args, minimum):
        seq, before, _, _, command, frame, _, _, decision, _ = args
        inputs = (frame, *clients(decision, before, command, frame, bounded=self.ledger.version >= 5))
        branch = independent_ablation(self.ledger, plan, record, minimum=minimum, inputs=inputs)
        if branch is None:
            return
        # Active concrete corrections can outlive their resolved gap.
        # That gap still depended on the failed ancestor and retires with it.
        disabled = set(self.ledger.library.methods)-set(branch.library.methods)
        invalid = {k for k, v in self.gap_parents.items() if v in disabled}
        left = [r for r in self.ledger.active.values() if r["method"] not in disabled]
        require(all(invalid.isdisjoint(t["dependencies"]) for t in branch.active.values()),
                "ancestor survives through a previously closed gap")
        old_count = len(left)
        alt = branch.forecast(seq, before, command, frame, *clients(decision, before, command, frame, bounded=self.ledger.version >= 5))
        require(label not in self.deletions and record["after"] == alt["seal"], "changed ticket after deletion")
        kept = {demand(branch.active[c["id"]], n) for c in alt["calls"] for n in c["members"]}
        gone = [c for c in plan["calls"] if c["id"] not in branch.active]
        keys = [demand(self.ledger.active[c["id"]], n) for c in gone for n in c["members"]]
        whole, same_shape = withdrawn_copy(self.ledger, record["child"], shape=True)
        reduced = whole.forecast(seq, before, command, frame, *clients(decision, before, command, frame, bounded=self.ledger.version >= 5))
        require(set(record["disabled"]).issubset(same_shape)
                and all(c["id"] in branch.active for c in reduced["calls"]), "erasure restored an answer")
        self.deletions[label] = dict(record, sequence=seq, members=len(keys), unknown=alt["unknown"],
            excluded_shape=same_shape, shape_remaining=len(reduced["calls"]), shape_seal=reduced["seal"],
            retired_gap_readers=old_count-len(branch.active),
            without_alternative=sum(k not in kept for k in keys), retained_members=len(kept))
        if self.ledger.version >= 4:
            replaced = sum(k in kept for k in keys)
            require(replaced == record["replacements"], "unbound replacement after erasure")
            self.metrics[label+"_replacements"] += replaced
        self.metrics[label+"_cases"] += 1
        self.metrics[label+"_removed_calls"] += len(gone)
        self.metrics[label+"_removed_outputs"] += len(keys)
        self.metrics[label+"_missing_outputs"] += sum(k not in kept for k in keys)
        if minimum == 1:
            self.other = branch
            self.disabled = set(self.ledger.library.methods)-set(branch.library.methods)

    def observe(self, args, plan, paid, *, entry=None):
        if len(args) == 8:
            args = (*args, None, None)
        if entry:
            issue = entry["issue"]
            for label, name, level in (("initial", "initial", 1), ("descendant", "withdrawal", 2)):
                if label not in self.deletions:
                    self.delete(label, issue[name], plan, args, level)
                else:
                    require(issue[name] is None, "duplicate erasure")
        seq, before, event, group, command, frame, frames, continuous, decision, check = args
        if self.controls:
            delayed_cost(self.ledger.library, plan, self.controls.delayed["live"])
        if self.ledger.version >= 4:
            obligations = [demand(self.ledger.active[c["id"]], n) for c in plan["calls"] for n in c["members"]]
            require(len(obligations) == len(set(obligations)), "duplicate issued vote")
            self.metrics["shadowed"] += plan["skipped"]
            self.metrics["unavailable"] += plan["unknown"]
        self.ledger.verify(*args[:8], plan, paid, decision, check)
        old = dict(self.direct.active)
        direct_plan = self.direct.forecast(seq, before, command, frame, *clients(decision, before, command, frame, bounded=self.ledger.version >= 5))
        if self.controls:
            delayed_cost(self.direct.library, direct_plan, self.controls.delayed["direct"])
        _, direct = self.direct.simulate(*args)
        require(not self.direct.library.methods and all(x["origin"] == "literal" for x in direct["repairs"]),
                "forbidden generator appeared in direct control")
        independent = answered(direct["uses"], old)
        self.metrics["direct_payments"] += len(independent)
        self.metrics["direct_supported"] += sum(a == {b} for a, b in independent.values())
        self.metrics["direct_repairs"] += len(direct["repairs"])
        live = answered(paid["uses"], self.proofs.readers)
        if self.controls:
            self.controls.record(args, live, paid, self.proofs.readers)
        self.metrics["live_payments"] += len(live)
        self.metrics["live_supported"] += sum(a == {b} for a, b in live.values())
        self.metrics["live_competing"] += sum(len(a) > 1 for a, b in live.values())
        self.metrics["direct_competing"] += sum(len(a) > 1 for a, b in independent.values())
        self.metrics["direct_only"] += len(independent.keys()-live.keys())
        self.metrics["live_only"] += len(live.keys()-independent.keys())
        for name, this, other in (("direct_only", independent, live), ("live_only", live, independent)):
            for key in sorted(this.keys()-other.keys(), key=repr):
                expected, actual = this[key]
                self.metrics[name+("_competing" if len(expected) > 1 else "_supported" if expected == {actual} else "_refuted")] += 1
                self.divergence.setdefault(name, dict(sequence=seq, ordinal=self.proofs.counts["events"]+1, event=event,
                    question=key, expected=sorted(expected), actual=actual))
        for key in live.keys() & independent.keys():
            require(live[key][1] == independent[key][1], "changed common obligation")
            a, truth = live[key]
            b = independent[key][0]
            if a != b:
                self.metrics["common_changed"] += 1
                if len(a) > 1 or len(b) > 1:
                    self.metrics["common_competing"] += 1
                else:
                    self.metrics["improved" if a == {truth} else "regressed" if b == {truth} else "neither"] += 1
        restored = None
        if self.other is not None:
            old = dict(self.other.active)
            other = entry["closed"]["alternative"]
            self.other.verify(*args[:8], entry["issue"]["other"], other, decision, check)
            restored = answered(other["uses"], old)
            previous = {self.ledger.library.methods[k]["definition"] for k in self.disabled}
            for u in other["uses"]:
                require(u["method"] not in self.disabled, "revived old authorization")
                if u["status"] != "unknown" and u["method"]:
                    size = len(u["members"])
                    self.metrics["alternative_paid"] += size
                    self.metrics["alternative_descendant"] += size*int(u["generation"] > 1)
                    self.metrics["alternative_rebuilt"] += size*int(u["method"] in self.rebuilt)
            for p in other["publications"]:
                if p["definition"] in previous:
                    require(p["id"] not in self.disabled and event in p["support"], "invalid rebuilt source")
                    self.rebuilt.add(p["id"])
        for gap in paid.get("obstructions", ()):
            self.gap_parents[gap["id"]] = gap["parent"]
        neutral = self.controls.match if self.ledger.version >= 4 else None
        self.proofs.note(self.ledger, plan, paid, independent, restored, neutral=neutral)

    def report(self):
        row = self.proofs.report()
        if self.controls:
            row["binding_controls"] = self.controls.report()
        row["deletions"] = self.deletions
        row["comparisons"] = dict(+self.metrics)
        row["first_divergences"] = self.divergence
        return row


def aggregate(rows, omit=None):
    def summarize(selected):
        control, notices = Counter(), Counter()
        for k in selected:
            notices.update(rows[k].get("notifications", {}).get("counts", {}))
            control.update(rows[k].get("binding_controls", {}).get("counts", {}))
        orders = {}
        if any("order_revisions" in item for item in rows.values()):
            require(all("order_revisions" in rows[k] for k in selected), "mixed order receipt versions")
            orders["order_revisions"] = dict(sum((Counter(rows[k]["order_revisions"]["counts"])
                                                  for k in selected), Counter()))
        return dict(games=len(selected), binding_controls=dict(control), **orders,
                    notifications=dict(notices),
                    repayments=dict(sum((Counter(rows[k].get("repayments", {})) for k in selected), Counter())),
                    shapes={s: n for k in selected for s, n in rows[k]["shapes"].items()},
                    **{name: dict(sum((Counter(rows[k][name]) for k in selected), Counter()))
                       for name in ("counts", "comparisons")})
    require(omit is None or omit in rows, "unknown omitted game")
    return dict(all=summarize(sorted(rows)), omitted=omit, games=rows,
                excluding=summarize(sorted(rows.keys()-{omit})) if omit else None)


def recover_history(game, source, stream, version):
    from scripts.v22_paid_revisions import Revisions
    state = Revisions(game, version)
    prior = before = None
    step = 0
    for seq, item in enumerate(archive(game, source)):
        event = digest([source, seq])
        command, data = item["action"], item["response"]
        if command[0]:
            trial = json.loads(next(stream))
            plan, decision = trial["issue"]["plan"], trial["issue"]["ticket"]
            paid, check = trial["closed"]["receipt"], trial["closed"]["check"]
            require(trial["event"] == event, "out of order or different payment")
            continuous = trial["closed"]["boundary"] == "continuous"
            args = (seq, before, event, event, command, prior["frame"][-1], data["frame"], continuous, decision, check)
            step += 1
            state.observe(step, args, plan, paid, entry=trial)
        prior, before = data, event
    return state.report()


def replay(directory, omit):
    frozen = json.loads((directory/"frozen.json").read_bytes())
    report = json.loads((directory/"report.json").read_bytes())
    version = report.get("method_protocol", 2 if "peak" in report else 1)
    rows = {}
    with gzip.open(directory/"review.jsonl.gz") as stream:
        for game, source in sorted(frozen["captures"].items()):
            row = recover_history(game, source, stream, version)
            expected = report["metrics"]["games"][game]
            for k, original in (("used", "used"), ("supported", "supported"), ("refuted", "refuted"),
                                ("generated", "generated"), ("third", "cross_purpose"), ("descendant", "successor")):
                require(row["counts"].get(k, 0) == expected.get(original, 0), "changed issue or member counts")
            rows[game] = row
        require(next(stream, None) is None, "extra historical payment")
    result = aggregate(rows, omit)
    require(result["all"]["comparisons"]["alternative_rebuilt"] == report["total_cost"]["after_rebuild"]
            and result["all"]["counts"]["after_third"] == report["total_cost"]["after_cross_purpose"],
            "wrong descendant or rebuilt count")
    return result


def checked_history(path, omit, *, legacy=None):
    """Use the corresponding full verifier first. Reopen the same bytes for causal accounting."""
    methods = (path/"manifest.json").is_file()
    require(not methods or legacy is None, "cannot override the signed methods producer")
    directory = path/"revisions" if methods else path
    files = [directory/name for name in ("frozen.json", "report.json", "lineages.json", "review.jsonl.gz")]
    if methods:
        files.extend((path/"manifest.json", path/"status.json"))
    pins = {f: file_digest(f) for f in files}
    if methods:
        checked = check_methods(path)
        authority = dict(commit=checked["commit"], archived_study=checked["archive"],
                         observed=checked["observed_revisions"],
                         equivalent_gain_edits=checked["gain_generations"])
    else:
        # The standalone historical trial does not sign an implementation commit.
        # Its command remains data; this path never executes that recorded command.
        original = json.loads((directory/"frozen.json").read_bytes())
        root = Path(original["command"][-1]).parents[1]
        pop = population()
        authority = dict(commit=None, archived_study=pop["archive"],
                         observed=review_revisions(directory, pop, root, legacy=legacy), equivalent_gain_edits=None)
    result = replay(directory, omit)
    require(all(file_digest(f) == expected for f, expected in pins.items()), "trial changed during accounting")
    return dict(scope="frozen_commands", claim="paired_on_observed_commands_only", control_authority=False,
                authority=authority, originals={f.name: h for f, h in pins.items()}, **result)


def main():
    import argparse
    from tests.bench.v22_method_public_chain import review_public

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="source", required=True)
    historical = commands.add_parser("history", help="complete methods directory or original revisions directory")
    historical.add_argument("path", type=Path)
    historical.add_argument("--omit", help="also recompute all margins without this game")
    legacy_argument(historical)
    trial = commands.add_parser("public", help="check the settled prefix of signed commands")
    trial.add_argument("public", type=Path)
    trial.add_argument("receipts", type=Path)
    trial.add_argument("manifest", type=Path)
    trial.add_argument("--focus", help="trace a particular generated reader and its actual counterexamples")
    args = parser.parse_args()
    if args.source == "history":
        data = checked_history(args.path.resolve(strict=True), args.omit, legacy=args.legacy_source)
    else:
        data = review_public(args.public, args.receipts, args.manifest, History, args.focus)
    print(json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")))


if __name__ == "__main__":
    main()

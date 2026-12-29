"""Prequential checks for visible-count maps. Never launches games or reads private state.

Python replays the native candidate on every historical invoice, or forecasts
against a previously signed public prefix. Real decisions remain unchanged.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from statistics import median_low

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_visible_maps import VisibleMaps, compose, visible_view
from tests.bench.v22_constraint_effects import answers, assess, compare, residual
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_method_chains import Direct, History
from tests.bench.v22_method_public_chain import review_public
from tests.bench.v22_revision_review import legacy_argument, review_revisions
from tests.bench.v22_task_cut import archive


def rederive(rows, query, lo, hi, cost):
    """Re-search all currently matching guards directly, without a method or cache.

    A release requires two distinct prior values and then a further matching
    independent test. A conditional release must also follow at least one
    earlier counterexample to the unconditional relation.
    """
    if len(rows) < 3:
        return None
    alternatives = defaultdict(set)
    for p in range(2, len(query)-1):
        if not lo <= query[p] <= hi:
            continue
        cost["direct_output_slots"] += 1
        cost["direct_equality_tests"] += len(rows)
        hit = [r["row"][p] == r["observed"] for r in rows]
        split = hit.index(False) if False in hit else -1
        for g in ([0] if split < 0 else range(1, len(query))):
            if g == p or query[g] == -1:
                continue
            cost["direct_conditions"] += 1
            observed = []
            for j, r in enumerate(rows):
                cost["direct_predicate_tests"] += 1
                if r["row"][g] == query[g]:
                    if not hit[j]:
                        break
                    observed.append((j, r["observed"]))
            else:
                if (len(observed) >= 3 and observed[-1][0] > split and
                        len(set(v for _, v in observed[:-1])) >= 2):
                    alternatives[len(observed)].add(query[p])
    if alternatives:
        best = alternatives[max(alternatives)]
        if len(best) == 1:
            return next(iter(best))
    return None


def baselines(rows, current, lo, hi):
    same = [r["observed"] for r in rows if r["row"][1] == current[1]]
    sample = same or [r["observed"] for r in rows]
    if not sample:
        return {}
    freq = Counter(sample)
    options = dict(last=sample[-1], median=median_low(sample), mode=min(freq, key=lambda n: (-freq[n], n)))
    return {k: v for k, v in options.items() if lo <= v <= hi}


def join(offer, shadow, profile):
    kept = compose(None, dict(choices=[dict(member=n, expected=value) for n, value in sorted(offer.items())]),
                   shadow, profile)
    return {p["member"]: p["expected"] for p in kept["choices"]}


def overlay(original, proposals, measurements):
    result = original.copy()
    for n, value in proposals.items():
        actual = measurements[n] if n in measurements else None
        status = "unknown" if actual is None else "supported" if value == actual else "refuted"
        result[n] = value, actual, status
    return result


def tally(counts, views, eligible):
    counts["ports"] += eligible
    for name, values in views.items():
        require(len(values) <= eligible, "excess aggregate votes")
        counts[name+"_missing"] += eligible-len(values)
        for _, _, status in values.values():
            counts[name+"_"+status] += 1
        if name != "v6":
            pair = Counter()
            compare(views["v6"], values, pair)
            counts.update({"vs_"+name+"_"+k: v for k, v in pair.items()})


def map_votes(records):
    return {c["member"]: (c["expected"], c["actual"], c["status"]) for c in records}


def unique_events(rows, event, group):
    return bool(group and all(group not in (r["group"], r["event"]) and event not in
                              (r["group"], r["event"]) for r in rows))


def guarded_lineage(trials, publications, removed, cases):
    """Only an actually contradicted earlier *choice* can credit this stricter chain."""
    release = {p["trial"]: key for key, p in publications.items()}
    uses = defaultdict(list)
    for c in cases:
        uses[c["choice"]["id"]].append(c)
    counts = Counter()
    proof = {}
    for index, t in trials.items():
        if not t["guard"]:
            continue
        ancestors = []
        for root, prior in trials.items():
            if prior["guard"] or (t["domain"], t["port"]) != (prior["domain"], prior["port"]):
                continue
            old = release.get(root)
            revoked = removed.get(old)
            if (not revoked or not revoked["published"] or revoked["event"] != t["negative"] or
                    2*revoked["sequence"]+1 != t["at"]):
                continue
            if any(c["event"] == revoked["event"] and c["choice"]["status"] == "refuted" for c in uses[old]):
                ancestors.append(old)
        if not ancestors:
            continue
        require(len(ancestors) == 1, "ambiguous prior map")
        counts["regenerated_on_used_failure"] += 1
        active = release.get(index)
        tested = []
        if active:
            counts["regenerated_published"] += 1
            for c in uses[active]:
                u = c["choice"]
                counts["regenerated_"+u["status"]] += 1
                if u["status"] == "unknown":
                    continue
                tested.append(c["sequence"])
                alternative = c["opportunities"]["unconditional"]
                if not alternative:
                    status = "fill"
                elif alternative[2] == "unknown":
                    status = "unpaired"
                else:
                    status = "same" if alternative[0] == u["expected"] else "changed"
                counts["regenerated_"+status+"_"+u["status"]] += 1
                if u["fresh"]:
                    counts["regenerated_fresh_"+u["status"]] += 1
            counts["regenerated_tested"] += bool(tested)
        proof[index] = dict(prior=ancestors[0], counterexample=t["negative"], release=active, tested=tested)
    return proof, counts


class Evaluation:
    def __init__(self):
        self.models = dict(v4=MethodReview(4), v6=MethodReview(6), direct=MethodReview(5))
        self.models["direct"].library = Direct(5)
        self.broad = VisibleMaps(guarded=False)
        self.counts = {k: Counter() for k in ("all", "residual", "work", "new_context")}
        self.raw = defaultdict(list)
        self.trials, self.releases, self.paid = {}, {}, set()
        self.retired = {}
        self.details = []
        self.known = None
        self.contexts = []

    def observe(self, args, original=None):
        seq, before, event, group, cmd, frame, frames, continuous, ticket, check = args
        counts = self.counts["work"]
        counts["steps"] += 1
        context = digest((frame, cmd))
        self.contexts.append(context)
        # No next observation, settlement flag, confirmation group or label
        # participates in these inputs, including those of the control arms.
        requests, profile = clients(ticket, before, cmd, frame, bounded=True)
        live = self.models["v6"]
        ready = live.previous and live.previous["event"] == before and seq == live.sequence+1 and cmd[0] not in (0, 7)
        area = len(frame)*len(frame[0])
        view = visible_view(profile, cmd, live.previous["command"], area) if ready else None
        plans = {name: m.forecast(seq, before, cmd, frame, requests, profile) for name, m in self.models.items()}
        use = plans["v6"]["visible"]
        probes = self.broad.propose(view, seq)
        broad = compose(view, probes, plans["v6"], profile)
        sel = {c["member"]: c["expected"] for c in use["choices"]}
        variants = {x: {} for x in ("last", "mode", "median", "rescan", "rescan_direct")}
        if view:
            for n, (lo, hi) in enumerate(view["limits"], 1):
                if lo == hi:
                    continue
                domain = tuple(view["key"]), area, n
                rows = self.raw[domain]
                counts["cached_guard_tests"] += len(live.maps.rules.get(domain, ()))
                value = rederive(rows, view["row"], lo, hi, counts)
                if value is not None:
                    variants["rescan"][n] = variants["rescan_direct"][n] = value
                if n in sel:
                    for label, value in baselines(rows, view["row"], lo, hi).items():
                        variants[label][n] = value
        for name in variants:
            variants[name] = join(variants[name], plans["direct" if name == "rescan_direct" else "v6"], profile)
        require(sel == variants["rescan"], "cached map differs from stand-alone direct search")

        # Reveal only after all policies are fixed. Old readers retain
        # shadow payments for contradiction handling, never an extra vote.
        replies = {}
        for name, model in self.models.items():
            again, replies[name] = model.simulate(*args)
            require(again == plans[name], "later answer changed an issue")
        if original:
            protocol = original[0]["version"]
            require(protocol in (4, 6), "expected registered v4 or v6")
            key = "v"+str(protocol)
            require(digest(plans[key]) == digest(original[0]) and digest(replies[key]) == digest(original[1]),
                    "different native invoice")
        eligible = bool(ready and continuous)
        cap = ticket.get("capability")
        settled = check.get("capability") or {}
        amounts = settled["values"]["totals"] if profile and settled.get("status") == "settled" else None
        measurements = {}
        if not eligible:
            self.raw.clear()
        elif view and amounts is not None:
            for n, (lo, hi) in enumerate(view["limits"], 1):
                if lo == hi:
                    continue
                domain = tuple(view["key"]), area, n
                rows = self.raw[domain]
                if unique_events(rows, event, group):
                    observations = amounts[n-1]
                    require(lo <= observations <= hi, "impossible received value")
                    measurements[n] = observations
                    rows.append(dict(row=view["row"], observed=observations, group=group, event=event))
                    counts["usable_observations"] += 1
                    counts["cached_training_slot_tests"] += len(rows)*(len(view["row"])-3)
        broad_paid = self.broad.settle(broad, view, event, before, group, amounts, eligible)
        result = replies["v6"]["visible"]
        self.track(seq, event, use, result, sel, measurements)
        v5 = assess(plans["v6"], replies["v6"])
        views = dict(v4=answers(replies["v4"]["uses"]), v5=v5,
                     direct=assess(plans["direct"], replies["direct"]),
                     v6=v5 | map_votes(result["results"]),
                     unconditional=v5 | map_votes(broad_paid["results"]))
        for name, proposed in variants.items():
            views[name] = overlay(views["direct"] if name == "rescan_direct" else v5, proposed, measurements)
        require(views["v6"] == views.pop("rescan"), "substitute or duplicate payment")
        if not profile:
            require(not any(views.values()), "total without a client")
            return
        forced, left = residual(cap, settled, views)
        ports = profile["binding"][1]
        tally(self.counts["all"], views, ports)
        tally(self.counts["residual"], left, ports-len(forced))
        if self.known is not None and context not in self.known:
            tally(self.counts["new_context"], left, ports-len(forced))
            counts["new_contexts"] += 1
        counts["known"] += len(forced)
        counts["known_paid"] += len(forced) if amounts is not None else 0
        for u in result["results"]:
            member = u["member"]
            previous = {name: values.get(member) for name, values in views.items()}
            old = v5.get(member)
            change = "fill" if old is None else "same" if u["expected"] == old[0] else "changed"
            counts[change+"_"+u["status"]] += 1
            if u["status"] == "refuted" and old and old[2] == "supported":
                counts["lost_supported"] += 1
            self.details.append(dict(event=event, before=before, sequence=seq, command=cmd,
                                     row=view["row"], choice=u, opportunities=previous))

    def track(self, seq, event, offer, result, selected, measurements):
        c = self.counts["work"]
        c["probes"] += len(offer["probes"])
        c["choices"] += len(selected)
        for row in result["results"]:
            require(row["id"] in self.releases and self.releases[row["id"]]["at"] < 2*seq,
                    "substitution before admission")
            require(measurements.get(row["member"]) == row["actual"], "wrong confirmation cohort")
            c["choice_"+row["status"]] += 1
            if row["guard"]:
                c["guarded_"+row["status"]] += 1
            if row["fresh"]:
                c["fresh_"+row["status"]] += 1
            if row["status"] != "unknown":
                self.paid.add(row["id"])
        for r in result["withdrawn"]:
            c["withdrawn_active" if r["published"] else "withdrawn_trial"] += 1
            self.retired[r["id"]] = dict(r, event=event, sequence=seq)
        for t in result["proposed"]:
            self.trials[t["id"]] = t
            c["trials"] += 1
            if t["guard"]:
                c["guarded_trials"] += 1
        for p in result["published"]:
            require(p["trial"] in self.trials and any(t["id"] == p["trial"] for t in offer["probes"])
                    and self.trials[p["trial"]]["at"] < 2*seq and p["at"] == 2*seq+1,
                    "no earlier proposal for release")
            self.releases[p["id"]] = p
            c["published"] += 1

    def finish(self):
        self.counts["work"]["used_maps"] = len(self.paid)
        self.counts["work"]["unpaid_maps"] = len(self.releases.keys()-self.paid)
        for cohort in ("all", "residual"):
            c = self.counts[cohort]
            for name in ("v4", "v5", "direct", "unconditional", "rescan_direct", "last", "mode", "median", "v6"):
                require(sum(c[name+"_"+x] for x in ("missing", "supported", "refuted", "unknown")) == c["ports"],
                        "unbalanced issued population")
        chains, numbers = guarded_lineage(self.trials, self.releases, self.retired, self.details)
        self.counts["work"].update(numbers)
        return dict(**self.counts, contexts=self.contexts, details=self.details, trials=self.trials, guarded_lineage=chains,
                    releases=self.releases, retired=self.retired)


def summarize(games):
    def totals(selected):
        data = dict(games=len(selected))
        for cohort in ("all", "residual", "work", "new_context"):
            c = Counter()
            for g in sorted(selected):
                c.update(games[g][cohort])
            data[cohort] = dict(c)
        return data
    best = max(sorted(games), key=lambda g: games[g]["residual"]["v6_supported"]-
               games[g]["residual"]["v5_supported"])
    return dict(totals=totals(games.keys()), omitted=best,
                without_best=totals(games.keys()-{best}), games=games)


def historical(directory, *, legacy=None):
    pop = population()
    pins = {p: file_digest(p) for p in (directory/"frozen.json", directory/"lineages.json",
                                        directory/"report.json", directory/"review.jsonl.gz")}
    frozen = json.loads((directory/"frozen.json").read_bytes())
    version = frozen["method_protocol"]
    require(version in (4, 6), "expected original v4 or candidate v6 history")
    proof = review_revisions(directory, pop, Path(frozen["command"][-1]).parents[1], legacy=legacy)
    games = {}
    with gzip.open(directory/"review.jsonl.gz") as stream:
        for game, source in sorted(pop["captures"].items()):
            replay = Evaluation()
            before = prior = None
            for i, item in enumerate(archive(game, source)):
                event, cmd, data = digest([source, i]), item["action"], item["response"]
                if cmd[0]:
                    paid = json.loads(next(stream))
                    require(event == paid["event"], "different source transition")
                    issue, closed = paid["issue"], paid["closed"]
                    args = (i, before, event, event, cmd, prior["frame"][-1], data["frame"],
                            closed["boundary"] == "continuous", issue["ticket"], closed["check"])
                    replay.observe(args, (issue["plan"], closed["receipt"]))
                before, prior = event, data
            games[game] = replay.finish()
        require(next(stream, None) is None, "extra payment")
    require(all(file_digest(p) == h for p, h in pins.items()), "changed historical file")
    return dict(scope="exploration_frozen_commands", version=version, control_authority=False,
                originals={p.name: h for p, h in pins.items()}, proof=proof, **summarize(games))


def old_contexts(game):
    """A conservative overlap test: same visible grid and command as in the original corpus."""
    result = set()
    source = population()["captures"].get(game)
    if source:
        prior = None
        for item in archive(game, source):
            if item["action"][0]:
                result.add(digest((prior, item["action"])))
            prior = item["response"]["frame"][-1]
    return result


class PublicEvaluation(History):
    def __init__(self, version):
        super().__init__(version)
        self.candidate = Evaluation()

    def observe(self, args, plan, paid, *, entry=None):
        super().observe(args, plan, paid, entry=entry)
        self.candidate.observe(args, (plan, paid) if plan["version"] in (4, 6) else None)

    def report(self):
        return dict(actual=super().report(), replay=self.candidate.finish())


def public(cases, familiar):
    old = defaultdict(set)
    sources = {}
    for i, (path, receipts, manifest) in enumerate(familiar):
        proof = review_public(path, receipts, manifest, PublicEvaluation)
        row = proof.pop("result")["replay"]
        old[proof["game"]].update(row["contexts"])
        sources[str(i)] = proof
    games, proofs = {}, {}
    for path, receipts, manifest in cases:
        game = path.parent.name
        require(game not in games, "duplicate game in blind cohort")
        contexts = old[game] | old_contexts(game)

        def factory(version):
            obj = PublicEvaluation(version)
            obj.candidate.known = contexts
            return obj
        proof = review_public(path, receipts, manifest, factory)
        replay = proof["result"].pop("replay")
        require(game == proof["game"] and replay["work"]["steps"] <= proof["checked"],
                "changed game payment scope")
        games[game], proofs[game] = replay, proof
    return dict(scope="sealed_public_prefix_shadow_only", control_authority=False,
                sources=proofs, earlier=sources, **summarize(games))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="source", required=True)
    trial = commands.add_parser("history")
    trial.add_argument("path", type=Path)
    legacy_argument(trial)
    trials = commands.add_parser("public")
    for name in ("--case", "--familiar"):
        trials.add_argument(name, nargs=3, type=Path, action="append", required=name == "--case",
                            default=[], metavar=("PUBLIC", "RECEIPTS", "MANIFEST"))
    options = parser.parse_args()
    result = (historical(options.path, legacy=options.legacy_source) if options.source == "history"
              else public(options.case, options.familiar))
    print(json.dumps(result, allow_nan=False, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()

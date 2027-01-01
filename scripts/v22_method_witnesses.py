"""Read a sealed methods stage and follow calls and their same-prefix ablations.

The history producer uses the event itself as its group. A disjoint later
event supports an archived calculation but cannot certify independent play.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import gzip
import json
from pathlib import Path
from time import perf_counter_ns

from scripts import v22_method_clients as clients
from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_generated_methods import MethodReview
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import independent_ablation, withdrawn_copy
from tests.bench.v14_computation_process import digest as method_digest
from tests.bench.v21_common_online import classify
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_task_cut import archive


def read(path):
    return json.loads(path.read_bytes())


def sealed(run, registration):
    """The input can also be an unmodified copy of the registered prefix."""
    base = run/"methods"
    rev = base/"revisions"
    reg = read(run/"registration.json")
    status = read(run/"status.json")
    stages = ("regression", "replay", "readers", "derived", "constructions", "refine", "methods")
    prefix = status["stages"][:len(stages)]
    require(file_digest(run/"registration.json") == registration == status["registration"] and
            reg["build"] == status["build"] and tuple(k["stage"] for k in prefix) == stages and
            all(k["start"] <= k["end"] for k in prefix) and
            all(a["end"] <= b["start"] for a, b in zip(prefix, prefix[1:])), "unsealed methods prefix")
    record = prefix[-1]
    stamp = read(base/"status.json")
    marker = read(base/"manifest.json")
    require(record["manifest"] == stamp["manifest"] == file_digest(base/"manifest.json") and
            record["status"] == file_digest(base/"status.json") and stamp["complete"] is True and
            marker["stage"] == stamp["stage"] == "methods" and not marker["verifier"]["dirty"] and
            marker["verifier"]["commit"] == reg["build"], "changed stage identity")
    summary = stamp["summary"]
    proof = summary["observed_revisions"]
    report, lessons = read(rev/"report.json"), read(rev/"frozen.json")
    require(proof["report"] == file_digest(rev/"report.json") and
            report["trace"] == file_digest(rev/"review.jsonl.gz") and
            report["lineages"] == file_digest(rev/"lineages.json") and
            report["seal"] == file_digest(rev/"frozen.json") and
            proof["totals"] == report["metrics"]["totals"] and
            not proof["control"] and not report["automatic_promotion"], "unbound revision evidence")
    corpus = population()
    require(lessons["captures"] == corpus["captures"] and lessons["source"] == corpus["archive"] and
            lessons["scope"] == "paid_receipts_only" and lessons["early_withdrawal"] == "first_use" and
            lessons["method_protocol"] == report["method_protocol"] and report["method_protocol"] in (7, 8),
            "unexpected archive or study protocol")
    return dict(registration=registration, build=reg["build"], root=record, report=proof["report"],
                protocol=report["method_protocol"], captures=lessons["captures"],
                trace=report["trace"], lineages=report["lineages"], calculation_only=summary["lineage"])


def tickets(ledger, plan):
    """The arbiter's role is purpose, bound value and member, even on repair."""
    result = {}
    for call in plan["calls"]:
        r = ledger.active[call["id"]]
        for member in call["members"]:
            key = (r["purpose"], r["rows"][0][0], member)
            require(key not in result and call["purpose"] == r["purpose"] and call["method"] == r["method"],
                    "mixed consumer roles")
            result[key] = (call["expected"], call["id"], call["method"])
    return result


def difference(full, removed):
    tally = Counter()
    changes = []
    for k in sorted(full.keys() | removed.keys()):
        a, b = full.get(k), removed.get(k)
        kind = "lost" if b is None else "added" if a is None else "changed" if a[0] != b[0] else (
            "substituted" if a[1] != b[1] else "unchanged")
        tally[kind] += 1
        if kind != "unchanged":
            changes.append(dict(role=list(k), prior=a, other=b, kind=kind))
    return dict(counts=tally, differences=changes)


def bound(ledger, item, published):
    """Select the exact proof used when issuing this reader, before later reproofs."""
    if not item["method"]:
        return None
    r = ledger.active[item["id"]]
    proof = ledger.library.proof(r["method"], r["roots"], r["at"])
    require(proof is not None and proof["roots"] == r["teaching"] and
            not r["teaching"].intersection(r["roots"]), "teacher leaked into new consumer")
    demos = tuple(t["scope"] for t in proof["examples"])
    p = published[r["method"], demos]
    require(p["definition"] == r["definition"] and p["generation"] == r["generation"] and
            r["invocation"] and r["program"] == item["program"] and p["line"] < item["line"],
            "detached program, use or proof")
    return dict(published=p["line"], claim=p["claim"], demonstrations=list(demos),
                definition=r["definition"], generation=r["generation"], parent=r["parent"],
                repair=item["line"], invocation=r["invocation"], reader=item["id"],
                method=r["method"], program=method_digest(r["program"]), syntax=r["program"],
                roots=sorted(r["roots"]), teaching=sorted(r["teaching"]))


class Journal:
    """One verified timeline, forked immediately before the registered deletion."""
    def __init__(self):
        self.published = {}
        self.bindings = {}
        self.methods = {}
        self.used = defaultdict(list)
        self.revoked = defaultdict(list)
        self.failures = {}
        self.first_repair = {}
        self.teachers = {}
        self.events = {}
        self.sources = {}
        self.contrasts = {}
        self.observations = {}

    def note(self, ledger, plan, receipt, line, before_key):
        seq, event = plan["sequence"], receipt["event"]
        require(event not in self.events, "repeated payment")
        when = dict(line=line, sequence=seq, event=event)
        self.events[event] = when
        self.sources[event] = before_key
        first_input = self.observations.setdefault(before_key, line)
        frozen = {(c["id"], n): c for c in plan["calls"] for n in c["members"]}
        for u in receipt["uses"]:
            if u["status"] == "unknown":
                continue
            n = u["members"][0]
            c = frozen[u["id"], n]
            require(c["expected"] == u["expected"] and c["method"] == u["method"] and
                    all(frozen[u["id"], k] == c for k in u["members"]), "unissued answer")
            reader, link = self.bindings[u["id"]]
            require(reader["line"] < line and event not in reader["events"], "own response read")
            obs = dict(when, reader=u["id"], command=plan["command"], purpose=u["purpose"],
                       expected=u["expected"], actual=u["actual"], status=u["status"],
                       sites=u["members"], inputs=c["inputs"], unseen=u["unseen"], new_role=u["new_role"])
            if link is None:
                if u["status"] == "supported":
                    scope = method_digest(dict(reader=reader["scope"], site=n))
                    example = dict(when, reader=u["id"], site=n, repair=reader["line"])
                    f = reader["failure"]
                    if f and reader["parent"]:
                        k = (f["event"], reader["parent"], reader["purpose"], tuple(reader["events"][:-1]), n)
                        example["failure"] = self.failures.get(k)
                    self.teachers.setdefault(scope, example)
                continue
            require(link["method"] == u["method"] and event not in (*link["teaching"], *link["roots"]),
                    "overlapping consumer event")
            same = any(self.sources.get(e) == before_key for e in (*link["teaching"], *link["roots"]))
            self.used[u["method"]].append(dict(obs, proof=link, repeated_input=same, first_input=first_input))
            if u["status"] == "refuted":
                for member in u["members"]:
                    k = (event, u["method"], u["purpose"], tuple(reader["events"]), member)
                    self.failures[k] = obs
        for x in receipt["withdrawn"]:
            if x["id"] in self.bindings:
                _, link = self.bindings[x["id"]]
                if link:
                    self.revoked[link["method"]].append(dict(when, **x))
        for p in receipt["publications"]:
            ids = tuple(p["demonstrations"])
            require(all(t in self.teachers for t in ids), "unbound demonstration")
            teacher_uses = [self.teachers[t] for t in ids]
            require(len(set(ids)) == len({t["event"] for t in teacher_uses}) == 2 and
                    all(t["event"] in p["support"] for t in teacher_uses), "missing independent examples")
            pub = dict(when, **p, examples=teacher_uses)
            self.published[p["id"], ids] = pub
            self.methods.setdefault(p["id"], pub)
        for x in receipt["repairs"]:
            item = dict(x, line=line)
            link = bound(ledger, item, self.published)
            self.bindings[item["id"]] = (item, link)
            if link:
                self.first_repair.setdefault(item["method"], link)

def first(calls, *, positive=False, purpose=None, after=0):
    return next((u for u in calls if u["line"] > after and (not positive or u["status"] == "supported")
                 and (purpose is None or u["purpose"] == purpose)), None)


def ladder(main, shadow, cut, difference_at_cut):
    """Keep temporal order separate from a paired read at the same instant."""
    root, line = cut["child"], cut["line"]
    old = main.methods[root]
    calls = main.used[root]
    paired = [u for u in calls if u["line"] == line]
    good = first(paired, positive=True)
    renewed = [p for k, p in shadow.methods.items() if p["definition"] == old["definition"]
               and k not in cut["disabled"] and p["line"] >= line and p["event"] in p["support"]]
    same = [u for p in renewed for u in shadow.used[p["id"]] if u["line"] > p["line"]]
    same.sort(key=lambda u: u["line"])
    good_purposes = {u["purpose"] for u in paired if u["status"] == "supported"}
    later = first([u for u in same if u["purpose"] in good_purposes], positive=True)
    previous = first([u for u in calls if u["line"] < line], positive=True)
    successful = {(u["reader"], n) for u in paired if u["status"] == "supported" for n in u["sites"]}
    changed = any(k["kind"] in ("changed", "lost") and (k["prior"][1], k["role"][2]) in successful
                  for k in difference_at_cut["differences"])
    missing = ("no_generated_call" if not paired else "no_supported_call_at_cut" if not good else
               "no_changed_output" if not changed else
               "no_fresh_publication" if not renewed else
               "no_supported_same_purpose_reuse" if not later else None)
    return dict(original=old, first_call=first(calls), first_positive=first(calls, positive=True),
                paid_at_cut=paired, supported_at_cut=good, supported_before_cut=previous,
                removal=cut, outputs=difference_at_cut, rebuilt=renewed, reused=later,
                first_rebuilt_miss=next((u for u in same if u["status"] == "refuted"), None),
                first_actual_revocation=next((x for x in main.revoked[root] if x["cause"] == "refutation"), None),
                paired_gap=missing, independent_confirmation=False,
                chronological_gap="no_positive_before_shadow_cut" if not previous else "no_independent_groups")


def consequence(ledger, plan, receipt):
    """Return actual effects of issued calls, even when another reader answers the same role."""
    by_site = {}
    for c in receipt["uses"]:
        for n in c["members"]:
            key = (c["id"], n)
            require(key not in by_site, "duplicate paid member")
            by_site[key] = c
    output = {}
    for role, value in tickets(ledger, plan).items():
        expected, reader, method = value
        u = by_site.pop((reader, role[2]))
        require(u["method"] == method and u["expected"] == expected and u["purpose"] == role[0],
                "wrong method at payment")
        output[role] = (expected, u["actual"], u["status"])
    require(not by_site, "payment without a reader")
    return output


def impact(full, other):
    changes = Counter()
    for role in full.keys() | other.keys():
        a, b = full.get(role), other.get(role)
        if a and b and a[2] != "unknown" and b[2] != "unknown":
            require(a[1] == b[1], "different outcomes for the same query")
        if (a and a[2] == "unknown") or (b and b[2] == "unknown"):
            changes["unmeasured"] += 1
            continue
        changes[(a[2] if a else "absent") + "_to_" + (b[2] if b else "absent")] += 1
    return changes


def lineage_contrast(ledger, plan, profile, alternative, book):
    """Counterfactual A is the long-lived removal, B deletes ancestors only now."""
    full, table = tickets(ledger, plan), {}
    for call in plan["calls"]:
        if call["generation"] <= 1:
            continue
        child = call["method"]
        if child not in table:
            removed, disabled = withdrawn_copy(ledger, child)
            trial = removed.forecast(plan["sequence"], plan["before"], plan["command"], *profile)
            table[child] = (tickets(removed, trial), disabled)
    results = {}
    for role, value in full.items():
        expected, reader, child = value
        if child not in table:
            continue
        other, disabled = table[child]
        earlier = alternative.get(role) if alternative is not None else None
        replacement = None
        if earlier:
            item, linked = book.bindings[earlier[1]]
            replacement = dict(line=item["line"], origin=item["origin"], generation=item["generation"],
                               id=earlier[1], program=method_digest(item["program"]), proof=linked)
        results[reader, role[2]] = dict(role=list(role), original=value,
                                        earlier=earlier, alternative_reader=replacement,
                                        has_earlier=alternative is not None, removed_now=other.get(role),
                                        disabled=disabled)
    return results


def contrasts(uses, journal):
    results = []
    for use in uses:
        for n in use["sites"]:
            q = journal.contrasts.get((use["line"], use["reader"], n))
            if q:
                results.append(q)
    return results


def natural(main, method):
    """An actual reader refutation, response, and reuse. Never infer by time alone."""
    for loss in main.revoked[method]:
        if loss["cause"] != "refutation":
            continue
        impacted = set(loss["members"])
        before = next((u for u in main.used[method] if u["reader"] == loss["id"] and
                       u["line"] < loss["line"] and u["status"] == "supported" and
                       impacted.intersection(u["sites"])), None)
        if not before:
            continue
        for key, pub in main.methods.items():
            if pub["parent"] != method or pub["line"] <= loss["line"]:
                continue
            links = [u for u in pub["examples"] if u.get("failure") and
                     u["failure"]["reader"] == loss["id"] and u["failure"]["event"] == loss["event"]
                     and u["site"] in impacted.intersection(before["sites"])]
            if not links:
                continue
            reused = next((u for u in main.used[key] if u["status"] == "supported" and
                           u["proof"]["claim"] == pub["claim"] and u["line"] > pub["line"]), None)
            if reused:
                return dict(first=before, loss=loss, teacher=links[0], publication=pub, later=reused,
                            ablated=contrasts([reused], main),
                            independent_confirmation=False)


def replay(game, source, version, rows, lineage):
    ledger, main = MethodReview(version), Journal()
    shadow = book = cut = changes = None
    before = prior = None
    checks = Counter()
    companion = None
    for seq, record in enumerate(archive(game, source)):
        cmd = record["action"]
        answer = dict(game_id=game, guid=source) | record["response"]
        event = digest([source, seq])
        if cmd[0]:
            line, entry = next(rows)
            raw, closed = entry["issue"], entry["closed"]
            plan, ticket = raw["plan"], raw["ticket"]
            frame = prior["frame"][-1]
            require(entry["event"] == event and plan["before"] == before and
                    plan["command"] == cmd and plan["sequence"] == seq, "crossed event")
            issue = clients.clients(ticket, before, cmd, frame, bounded=True)
            args = (frame, *issue)
            if raw["withdrawal"] is not None:
                sub = independent_ablation(ledger, plan, raw["withdrawal"], inputs=args)
                require(companion is None and sub is not None, "unexpected descendant deletion")
                alt = sub.forecast(seq, before, cmd, *args)
                companion = dict(line=line, sequence=seq, event=event, withdrawal=raw["withdrawal"],
                                 delta=difference(tickets(ledger, plan), tickets(sub, alt)))
            if raw["initial"] is not None:
                require(cut is None, "second initial withdrawal")
                shadow = independent_ablation(ledger, plan, raw["initial"], minimum=1, inputs=args)
                require(shadow is not None and raw["other"]["seal"] == raw["initial"]["after"],
                        "wrong ablation prefix")
                book = deepcopy(main)
                cut = dict(raw["initial"], sequence=seq, prefix=before)
                require(cut == lineage["withdrawal"]["initial"], "different prior deletion")
                cut.update(line=line, event=event)
                changes = difference(tickets(ledger, plan), tickets(shadow, raw["other"]))
                changes["answers"] = impact(consequence(ledger, plan, closed["receipt"]),
                                            consequence(shadow, raw["other"], closed["alternative"]))
            if any(c["generation"] > 1 for c in plan["calls"]):
                shared = None if shadow is None else tickets(shadow, raw["other"])
                for (reader, n), pair in lineage_contrast(ledger, plan, args, shared, book).items():
                    main.contrasts[line, reader, n] = pair
            action = dict(id=cmd[0])
            if cmd[0] == 6:
                action.update(x=cmd[1], y=cmd[2])
            row = dict(event_id=event, before_ref=before, sequence=seq, action=action)
            boundary = classify(prior, row, answer)
            require(closed["boundary"] == boundary, "unbound payment boundary")
            inputs = (seq, before, event, event, cmd, frame, answer["frame"], boundary == "continuous")
            verified = ledger.verify(*inputs, plan, closed["receipt"], ticket, closed["check"])
            require(digest(verified) == digest(entry["checked"]), "changed method settlement")
            before_key = digest([frame, cmd])
            main.note(ledger, plan, closed["receipt"], line, before_key)
            checks["receipts"] += 1
            if shadow is not None:
                shadow.verify(*inputs, raw["other"], closed["alternative"], ticket, closed["check"])
                book.note(shadow, raw["other"], closed["alternative"], line, before_key)
                checks["alternate"] += 1
            else:
                require(raw["other"] is None and closed["alternative"] is None, "unrequested fork")
        before, prior = event, answer
    require(checks["receipts"] == 50 and (cut is None) == ("initial" not in lineage["withdrawal"]),
            "missing or incomplete game")
    links = ladder(main, book, cut, changes) if cut else None
    methods = {}
    for k, pub in main.methods.items():
        a = first(main.used[k])
        ok = first(main.used[k], positive=True)
        fail = next((x for x in main.revoked[k] if x["cause"] == "refutation"), None)
        gap = ("no_third_binding" if k not in main.first_repair else "no_paid_call" if not a else
               "no_positive_receipt" if not ok else "no_independent_groups")
        methods[k] = dict(publication=pub, bound=main.first_repair.get(k), first_call=a,
                          first_positive=ok, refutation=fail, first_gap=gap, natural=natural(main, k))
    checks["matched_descendant_sites"] = len(main.contrasts)
    return dict(game=game, source=source, methods=methods, cut=links, descendant=companion, checks=checks)


def audit(root, out, pin):
    header = sealed(root, pin)
    code = file_digest(Path(__file__))
    rev = root/"methods"/"revisions"
    lineage = read(rev/"lineages.json")
    require(not out.resolve().is_relative_to(root.resolve()) and not out.resolve().is_relative_to(ROOT),
            "keep review outside trial and repository")
    out.mkdir(parents=True, exist_ok=False)
    start = perf_counter_ns()
    totals, breaks, gaps = Counter(), Counter(), Counter()
    files = {}
    with gzip.open(rev/"review.jsonl.gz") as st:
        records = enumerate(map(json.loads, st), 1)
        for game, source in sorted(header["captures"].items()):
            entry = replay(game, source, header["protocol"], records, lineage[game])
            target = out/(game+".json")
            save(target, entry)
            files[game] = file_digest(target)
            totals.update(entry["checks"])
            totals["methods"] += len(entry["methods"])
            totals["actual_descendant"] += sum(bool(v["natural"]) for v in entry["methods"].values())
            gaps.update(x["first_gap"] for x in entry["methods"].values())
            cut = entry["cut"]
            if cut:
                totals["initial"] += 1
                breaks[cut["paired_gap"] or "paired_positive"] += 1
                totals["republications"] += len(cut["rebuilt"])
                totals["chronological_positive"] += int(bool(cut["supported_before_cut"]))
            print(game, len(entry["methods"]), cut["paired_gap"] if cut else "-", flush=True)
        require(next(records, None) is None and totals["receipts"] == 1250, "extra or missing payments")
    require(sealed(root, pin) == header, "unstable trial")
    require(file_digest(Path(__file__)) == code, "changed diagnostic reader")
    result = dict(header=header, files=files, totals=totals, paired=breaks, gaps=gaps,
                  elapsed_ns=perf_counter_ns()-start, code=code,
                  confirmation="event_only", control=False, formal_acceptance=False)
    save(out/"chains.json", result)
    print(totals, breaks, gaps)
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("registration")
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    audit(args.root, args.out, args.registration)


if __name__ == "__main__":
    main()

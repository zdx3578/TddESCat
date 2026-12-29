"""V22 task 58. Distinguish proof-preserving delta updates from checkpoint continuation."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import read_public_file
from scripts.v22_frame_sources import check_binding
from scripts.v22_health import History, identity, rate, require
from scripts.v22_incremental_counts import Counts, lineage
from scripts.v22_incremental_tickets import source_ticket


from scripts.v22_effect_metrics import INCREMENTAL as TASK_RATES


def _rates(counts):
    result = {}
    for label, (hit, total) in TASK_RATES["58"].items():
        n, d = counts.get(hit, 0), counts.get(total, 0)
        require(type(n) is type(d) is int and 0 <= n <= d, "58 invalid "+label)
        result[label] = rate(n, d)
    return result


def _natural(*numbers):
    require(all(type(n) is int and n >= 0 for n in numbers), "58 invalid population")


def _digest(*refs):
    require(all(type(ref) is str and re.fullmatch("[a-f0-9]{64}", ref) for ref in refs),
            "58 invalid evidence identity")


def _ticket(row, counts, pending):
    ticket = row["ticket"]
    status = ticket["status"]
    require(status in ("unobserved", "fallback", "incremental"), "58 unknown ticket stage")
    if status != "incremental":
        pending[status] += 1
        return None
    counts["ticket_due"] += 1
    _digest(*(ticket[k] for k in ("expected", "prior", "current", "dispatch", "source")))
    _natural(*(ticket[k] for k in ("modified", "added", "examined", "changed_pages", "changed_descriptors",
                                   "reused_pages", "rows", "unique")))
    require(ticket["dispatch"] != ticket["source"] and ticket["unique"] <= ticket["rows"]
            and ticket["modified"]+ticket["added"] <= ticket["examined"]
            and ticket["changed_descriptors"] <= ticket["changed_pages"], "58 impossible ticket change")
    counts.update({k:ticket[k] for k in ("examined", "changed_pages", "reused_pages", "changed_descriptors")})
    counts.update(ticket_source_rows=ticket["rows"], ticket_distinct_sources=ticket["unique"])
    if ticket["elapsed_ns"] is None:
        pending["missing_source_timing"] += 1
    else:
        _natural(ticket["elapsed_ns"])
        counts.update(ticket_timed=1, source_checkpoint_ns=ticket["elapsed_ns"])
    mismatch = next((label for key, label in (("prior","dispatch"), ("current","continuation"),
                                             ("reader","settlement"))
                     if ticket[key] is not None and ticket[key] != ticket["expected"]), None)
    fault = ticket["first_difference"]
    require((not fault and mismatch is None) or (fault and fault["stage"] == mismatch
            and fault["expected"] != fault["actual"]), "58 ambiguous first difference")
    if ticket["reader"] is None and not mismatch:
        pending["missing_reader"] += 1
        return None
    if ticket["reader"] is not None:
        _digest(ticket["reader"])
    counts.update(ticket_checked=1, ticket_exact=int(mismatch is None))
    return mismatch is None


def _operations(tables, steps, shared, counts, pending, revisions, signals, resets):
    index = {t["operation"]: t for t in tables}
    # A signed consumer of an earlier operation may have run before the replacement.
    # Only the current proof can establish a post-revision read.
    superseded = {t["parent"] for t in tables if t["parent"] and
                  (t["snapshot"] != t["before"] or t["status"] == "withdrawn_output")}
    seen_costs, slots, projections, reads = set(), set(), set(), set()
    generations = {g["generation"]: g for g in shared}
    require(len(generations) == len(shared), "58 repeated query ledger")
    for g in shared:
        _natural(g["calls"], g["publication_ns"])
        _digest(g["root"])
    for t in lineage(tables):
        ref, cutoff = t["operation"], t["cutoff"]
        _digest(ref, t["snapshot"], t["support"], t["value"])
        require(cutoff in steps and t["sources"] == sorted(set(t["sources"])), "58 foreign or future source")
        step = steps[cutoff]
        if "reset_frame" in t:
            require(t["reset_frame"][0] not in steps, "58 action rebound as RESET")
            check_binding(t["reset_frame"], t["sources"], step["step"], resets)
        else:
            require(all(r in steps and steps[r]["step"] <= step["step"] for r in t["sources"]),
                    "58 foreign or future source")
        _natural(t["rows"], t["groups"])
        status, delta, delivery = t["status"], t["delta"], t["delivery"]
        if status in ("missing_sources", "missing_predecessor", "missing_delivery"):
            require(not t["readers"] and not t.get("projections"), "58 unverified consumer")
            pending[status] += 1
            continue
        require(delivery and type(delivery["available"]) is bool and
                delivery["rebuilt"]+delivery["carried"] == t["groups"], "58 bucket population")
        _natural(delivery["rebuilt"], delivery["carried"])
        if delta is None:
            require(t["change"] is None and t["before"] is None and t["parent"] is None
                    and delivery["carried"] == 0, "58 initial count reused state")
            expected = "initialized"
        else:
            old = index[t["parent"]]
            require(old["snapshot"] == t["before"] and old["delivery"]["available"]
                    and old["status"] in ("initialized", "verified_unchanged", "recomputed")
                    and all(old[k] == t[k] for k in ("cutoff", "instance", "method", "purpose"))
                    and identity(t["change"]) == identity(delta)
                    and delta["inspected"] == old["rows"] + t["rows"]
                    and old["rows"] + delta["inserted"] - delta["removed"] == t["rows"],
                    "58 changed predecessor or row balance")
            _natural(*delta.values())
            require(set(t["witness"]) == {k for k in ("inserted","removed","replacements") if delta[k]},
                    "58 missing edit witness")
            for k, w in t["witness"].items():
                require((w["before_sources"] is not None) == (k != "inserted")
                        and (w["after_sources"] is not None) == (k != "removed")
                        and bool(w["before"]) == (k != "inserted") and bool(w["after"]) == (k != "removed")
                        and w["before"] != w["after"], "58 ambiguous edit proof")
            expected = "verified_unchanged" if t["snapshot"] == t["before"] else "recomputed"
            if expected == "verified_unchanged":
                require(t["support"] == old["support"] and t["value"] == old["value"]
                        and not any(v for k, v in delta.items() if k != "inspected"), "58 stale unchanged support")
            counts.update(scanned_rows=delta["inspected"], domain_rows=t["groups"], rebuilt=delivery["rebuilt"],
                          carried=delivery["carried"], inserted=delta["inserted"], removed=delta["removed"],
                          replacements=delta["replacements"])
        require(status == (expected if delivery["available"] else "withdrawn_output"), "58 false count status")
        counts[status] += 1
        for item in t["readers"]:
            use = (ref, item["reader"], identity(item["port"]), item["event"])
            target = steps.get(item["event"])
            require(use not in reads and target and item["cutoff"] == cutoff == target["before"]
                    and step["segment"] == target["segment"] and type(item["adopted"]) is bool,
                    "58 stale, repeated or unsigned count reader")
            reads.add(use)
            if ref in superseded:
                pending["superseded_reader"] += 1
            else:
                counts.update(reads=1, adopted=int(item["adopted"]))
        for p in t.get("projections", []):
            _digest(p)
            require(p not in projections and delta and t["output"] and expected == "recomputed",
                    "58 duplicate or unrelated delta projection")
            projections.add(p)
            counts["projection_reads"] += 1
        used = bool(t.get("projections") or t["readers"] and ref not in superseded)
        if not delivery["available"]:
            require(not t["readers"] and not t.get("projections"), "58 withdrawn operation was consumed")
            pending["withdrawn_output"] += 1
        elif delta:
            counts.update(rebuildable=1, exact=1, delivered=1, used=int(used))
            signals[step["step"], t["purpose"]+"/"+t["method"]].append(True)
            if not used:
                pending["no_confirmed_count_reader"] += 1
            if not t["cost"]:
                pending["missing_delta_price"] += 1
            if expected == "recomputed" and old["support"] != t["support"]:
                counts.update(proof_revisions=1, revision_reads=int(used))
                revisions.append(dict(event=cutoff, step=step["step"], parent=t["parent"], child=ref,
                                      changed_value=old["value"] != t["value"], consumed=used,
                                      evidence=t["witness"], independent=False))
        for p in t["cost"]:
            slot = (p["generation"], p["ordinal"])
            require(slot[0] in generations and 0 < slot[1] <= generations[slot[0]]["calls"]
                    and p["ref"] not in seen_costs and slot not in slots, "58 duplicate or foreign charge")
            _digest(p["ref"])
            seen_costs.add(p["ref"])
            slots.add(slot)
            _natural(p["ordinal"], p["wall_ns"])
            if delta:
                _natural(p["acquire_delta_ns"])
                overhead = 0
                if p["reference_ns"] is not None:
                    _natural(p["reference_ns"], p["isolation_ns"])
                    overhead = p["reference_ns"] + p["isolation_ns"]
                    counts.update(paired_prices=1, reference_ns=p["reference_ns"])
                require(overhead + p["acquire_delta_ns"] <= p["wall_ns"], "58 overlapping price")
                counts.update(prices=1, wall_ns=p["wall_ns"], acquire_delta_ns=p["acquire_delta_ns"],
                              maintenance_ns=p["wall_ns"]-overhead)
            search = p["search"] or {}
            if (search.get("rebind") or {}).get("status") == "rebound":
                previous = index.get(search["previous"])
                require(previous and previous["method"] == t["method"] and search["status"] == "reused"
                        and steps[previous["cutoff"]]["step"] < step["step"] and t["sources"] == [cutoff],
                        "58 borrowed rebind")
                if steps[previous["cutoff"]]["segment"] == step["segment"]:
                    counts.update(rebound=1, rebound_reads=int(used))
                else:
                    pending["reset_between_versions"] += 1


def _task(events, width, shared, resets=None):
    require(type(width) is int and width > 0, "58 invalid window")
    counts = Counter({k:0 for pair in TASK_RATES["58"].values() for k in pair})
    pending, signals, histories = Counter(), defaultdict(list), {}
    unresolved, revisions, tables = [], [], []
    index, markers = {}, set()
    for n, row in enumerate(events, 1):
        ref = row["event"]
        _natural(row["segment"], row["action"][0])
        require(type(row["step"]) is int and row["step"] == n and ref not in index
                and row["action"][0] in range(1,8), "58 repeated or unordered event")
        index[ref] = row
        ok = _ticket(row, counts, pending)
        if ok is not None:
            signals[n,"ticket"].append(ok)
            if not ok:
                unresolved.append(dict(step=n, event=ref, age=len(events)-n, reason="changed_ticket_source",
                                       error=row["ticket"]["first_difference"]))
        for marker in row.get("omissions", []):
            require(marker["cutoff"] == ref and marker["operation"] not in markers, "58 invalid omission")
            markers.add(marker["operation"])
            pending[marker["reason"]] += 1
        for t in row.get("counts", []):
            require(t["cutoff"] == ref, "58 count outside its capture event")
            tables.append(t)
    _operations(tables, index, shared, counts, pending, revisions, signals, resets or {})
    for (n, purpose), outcomes in sorted(signals.items()):
        row = events[n-1]
        scope = str(row["segment"])+"/"+str(row["action"][0])+"/"+purpose
        histories.setdefault(scope, History(width)).update(n, all(outcomes))
    if not counts["rebuildable"]:
        pending["no_count_update_observed" if tables else "no_count_capture"] += 1
    return dict(counts=dict(counts), rates=_rates(counts), events=events, shared=shared,
                state="violation" if unresolved else "checked" if signals else "unobserved",
                first_error=next(iter(unresolved), None), unresolved=unresolved, pending=dict(pending),
                revisions=revisions, last_checked=len(events), histories={k:h.read() for k,h in histories.items()})


class Effects:
    def __init__(self, public, width):
        self.public, self.width = Path(public), width
        self.session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.counts = Counts(self.public, self.session.get("count_dependency_version", 0))
        self.sequence, self.actions, self.steps = {}, {}, []
        self.game = self.previous = self.result = self.prefix = None
        self.resets = self.segment = 0

    def on_count(self, address, rec, snapshot):
        require(self.result is None, "58 closed review")
        self.counts.on_count(address, rec, snapshot)

    def check(self, event, decision, check, prior, data, ledger):
        from scripts.v22_operational import action
        from scripts.v22_receipts import observation

        ref, command = event["event_id"], list(action(event["action"]))
        self.game = self.game or data["game_id"]
        require(self.result is None and self.game == data["game_id"] and ref not in self.sequence
                and event["completion"] == "confirmed" and event["before_ref"] ==
                (self.previous and self.previous["event_id"]), "58 detached event "+ref)
        self.sequence[ref] = event["sequence"]
        self.prefix = identity([self.prefix or identity([self.game]), command, observation(data)])
        if not command[0]:
            self.counts.frames.observe(event, len(self.steps))
            self.resets += 1
            self.segment += 1
        else:
            item = ledger.rows[-1]
            require(self.previous and item["event"] == ref == check["event_ref"]
                    and item["step"] == len(self.steps)+1 and item["segment"] == self.segment
                    and item["command"] == decision["command_id"] == event["command_ref"]
                    and item["before"] == event["before_ref"] == decision["before_ref"]
                    and item["decision"] == event["dispatch"]["decision_sha256"]
                    and event["action"] == decision["action"] == check["action"]
                    and list(item["action"]) == command, "58 unrelated issued reader "+ref)
            step = {k:item[k] for k in ("event","step","before","command","decision","segment","boundary")}
            step.update(action=command, response=event["response_blob"])
            self.actions[step["before"]] = step["step"], step["command"]
            try:
                ticket = dict(status="unobserved")
                if self.session.get("source_semantics_version") == 1:
                    ticket = source_ticket(self.public, dict(step, action_record=event["action"]), event, check,
                                           self.previous, self.sequence)
                self.counts.consume(event, decision, check, prior)
                self.steps.append(dict(step, ticket=ticket))
                self.segment += int(step["boundary"] != "continuous")
            except (KeyError, TypeError, ValueError, IndexError, OSError) as exc:
                raise ValueError(f"58 {ref} step {step['step']}: {exc}") from exc
        self.previous = {k:event[k] for k in ("event_id","sequence","response_blob")}

    def finish(self, summary):
        require(summary["game"] == self.game and summary["actions"] == len(self.steps)
                and summary["last_prefix"] == self.prefix and summary["resets"] == self.resets, "58 crossed attempt")
        if self.result is not None:
            return self.result
        tables, markers, shared = self.counts.collect(self.sequence, self.actions)
        index = {s["event"]:s for s in self.steps}
        for label, items in (("counts",tables), ("omissions",markers)):
            for t in items:
                require(t["cutoff"] in index, "58 unbound capture cutoff")
                index[t["cutoff"]].setdefault(label, []).append(t)
        task = _task(self.steps, self.width, shared, self.counts.frames.entries)
        self.result = dict(version=1, game=self.game, actions=len(self.steps), resets=self.resets,
                           last_prefix=self.prefix, width=self.width, tasks={"58":task},
                           control_gain=None, net_savings_ns=None)
        self.result["seal"] = identity(self.result)
        return self.result


def batch(rows):
    games, receipts, operations = set(), set(), set()
    totals = Counter()
    for row in rows:
        health, summary, game = row["health"], row["receipts"], row["game"]
        report = health["incremental_effects"]
        _natural(report["actions"], report["resets"], summary["actions"], summary["resets"])
        require(game not in games and report["game"] == game == summary["game"] and
                report["version"] == 1 and type(report["version"]) is int and report["tasks"].keys() == {"58"}
                and report["last_prefix"] == summary["last_prefix"] and report["resets"] == summary["resets"]
                and report["control_gain"] is None and report["net_savings_ns"] is None, "58 mixed game evidence")
        games.add(game)
        task = report["tasks"]["58"]
        events = task["events"]
        require(len(events) == report["actions"] == summary["actions"], "58 missing receipt")
        if "construct_effects" in health:
            omissions = health["construct_effects"]["tasks"]["44"]["physical"]["omissions"]
            sampled = Counter("CountDistinct_"+m["reason"] for r in events for m in r.get("omissions", ())
                              if m.get("kind") == "CountDistinct")
            require(dict(sampled) == {k:v for k,v in omissions.items() if k.startswith("CountDistinct_")},
                    "58 missing count capture marker")
        resets = {}
        if "evidence" in health:
            resets = {r["event"]: (r["step"], r["response"]) for r in health["evidence"]["events"]
                      if not r["action"][0] and r["boundary"] == "reset"}
            paid = [r for r in health["evidence"]["events"] if r["action"][0]]
            for r, s in zip(events, paid, strict=True):
                require(all(r[k] == s[k] for k in ("event","step","action","before","command","decision",
                                                   "segment","response","boundary")) and
                        r["ticket"].get("dispatch", s["dispatch"]) == s["dispatch"], "58 foreign payment")
        for e in events:
            require(e["event"] not in receipts, "58 duplicate receipt")
            receipts.add(e["event"])
            for t in e.get("counts", []):
                require(t["operation"] not in operations, "58 reused count operation")
                operations.add(t["operation"])
        replay = _task(events, report["width"], task["shared"], resets)
        require(identity(replay) == identity(task) and
                identity({k:v for k,v in report.items() if k != "seal"}) == report["seal"],
                "58 altered denominator, trend, first error or seal")
        require(not replay["first_error"], "58 incorrect continuation "+str(replay["first_error"]))
        if replay["pending"].get("missing_reader"):
            gap = next(r for r in events if r["ticket"]["status"] == "incremental" and r["ticket"]["reader"] is None)
            raise ValueError(f"58 missing reader at {gap['event']} step {gap['step']}")
        totals.update(task["counts"])
    return dict(tasks={"58":dict(counts=dict(totals), rates=_rates(totals))}, control_gain=None, net_savings_ns=None)

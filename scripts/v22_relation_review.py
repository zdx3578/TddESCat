"""Reconcile public effects with the exact signed actions. No access from the solver."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import open_public_file, read_public_file
from scripts.v22_health import History, require
from scripts.v22_health_catalog import reviewed_rates
from scripts.v22_operational import action
from scripts.v22_order_frontier import frontier_observations, order_frontier
from scripts.v22_origin_routes import OriginRouteReview
from scripts.v22_role_handoffs import RoleHandoffReview


def order_observations(public, sequence, segments, width):
    """One observation per guard/action and prefix, never per posting or tied program."""
    folder = Path("learning/operations")
    readings, omissions = defaultdict(list), Counter()
    for path in sorted((public/folder).glob("*.json")):
        with open_public_file(public, folder/path.name) as (stream, _):
            # RunStore's family is the first field. Do not deserialize unrelated computation graphs.
            family = re.match(rb'^\{"family":"([a-z_]+)",', stream.peek(96))
            if family and family[1] != b"orders":
                continue
            raw = stream.read()
        item = json.loads(raw)
        if item.get("family") != "orders" or item.get("operation") != "recall":
            continue
        cutoff = item["cutoff"]
        require(cutoff in sequence, "order recall outside public prefix")
        if item.get("status") in ("sample_limit", "omitted_size"):
            omissions[item["status"]] += 1
            continue
        require(sha256(raw).hexdigest() == path.stem, "order recall address mismatch")
        try:
            reading = order_frontier(item["body"], sequence, cutoff)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError(f"order recall {cutoff} {path.stem}: {exc}") from exc
        readings[cutoff].append(dict(operation=path.stem, **reading))
    return order_windows(readings, omissions, sequence, segments, width)


def order_windows(readings, omissions, sequence, segments, width):
    counts = Counter()
    histories, rows = {}, []
    previous = None
    for ref in sorted(readings, key=sequence.__getitem__):
        segment, step = segments[ref]
        if segment != previous:
            histories.clear()
        previous = segment
        group = readings[ref]
        signals = frontier_observations(group, ref)
        outcomes = {}
        for key, ok in signals.items():
            if key not in histories:
                histories[key] = History(width)
            outcomes[key] = histories[key].update(step, ok)
        checked = [r for r in group if r["status"] == "checked"]
        counts.update(sampled=len(group), verified=len(checked), compared=len(signals),
                      separated=sum(signals.values()),
                      reordered=sum(r["without_both"]["moved"] > 0 for r in checked),
                      changed_first=sum((r["without_both"]["first"] or {}).get("position") == 1 for r in checked))
        rows.append(dict(cutoff=ref, step=step, segment=segment, recalls=group, signals=signals, histories=outcomes))
    return dict(rows=rows, counts=dict(counts), omitted_markers=dict(omissions), control_gain=None)


def counts_for(role, origin, order):
    """Keep populations distinct. Slot reuse, wire sharing and realized time are different measurements."""
    counts = Counter()
    for kind, report in (("role", role["totals"]), ("source", origin["counts"]), ("order", order["counts"])):
        counts.update({kind+"_"+k: value for k, value in report.items()})
    counts["source_not_slower"] = counts["source_timed"] - counts["source_slower"]
    require(counts["role_attempted"] + counts["role_pending"] == counts["role_opportunities"]
            and counts["role_unresolved"] + counts["role_consumed"] == counts["role_attempted"]
            and counts["role_repeated_reads"] + counts["role_inputs"] == counts["role_reads"]
            and counts["source_reused"] <= counts["source_eligible"]
            and 0 <= counts["source_not_slower"] <= counts["source_timed"] <= counts["source_reused_compared"]
            and counts["order_separated"] <= counts["order_compared"] <= counts["order_verified"],
            "inconsistent relation populations")
    return counts


class RelationReview:
    """Accumulate role and source checks in the same pass over raw frames as the action ledger."""
    def __init__(self, public, width):
        self.public, self.width = public, width
        session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.enabled = bool(session.get("role_resolution_version") and session.get("source_capability_version"))
        if self.enabled:
            self.roles = RoleHandoffReview(public, width, session)
            self.sources = OriginRouteReview(public, width=width)
            self.sequence, self.segments = {}, {}
            self.segment = 0

    def check(self, event, decision, check, prior, response, actual):
        if not self.enabled:
            return
        ref = event["event_id"]
        require(ref not in self.sequence, "duplicate relation event")
        self.sequence[ref] = len(self.sequence)+1
        reset = not event["action"]["id"]
        require(reset == (actual is None), "missing relation receipt or action on reset")
        boundary = reset or actual["boundary"] != "continuous"
        if boundary:
            self.sources.histories.clear()
        role = self.roles.observe(event, check, prior, response, isolated=boundary)
        origin = self.sources.check(event, decision, check)
        if reset:
            require(role is None and origin is None, "relation use on reset")
            self.segment += 1
        else:
            require(role["event"] == actual["event"] == origin["event"] == ref
                    and role["step"] == actual["step"] == origin["step"]
                    and role["command"] == actual["command"] == origin["command"]
                    and role["before"] == actual["before"] == event["before_ref"]
                    and role["receipt"] == event["response_blob"]
                    and list(action(role["action"])) == list(actual["action"])
                    and actual["segment"] == self.segment
                    and actual["decision"] == event["dispatch"]["decision_sha256"],
                    f"foreign relation consumer at {ref}")
            origin["segment"] = role["segment"] = self.segment
            role["action_boundary"] = actual["boundary"]
            origin.update(before=role["before"], receipt=role["receipt"], decision=actual["decision"])
            if boundary:
                self.segment += 1
                self.sources.histories.clear()
        self.segments[ref] = self.segment, len(self.roles.rows)

    def finish(self, summary, *, methods=None):
        if not self.enabled:
            return {}
        roles = self.roles.finish()
        origins = self.sources.finish(summary["actions"])
        orders = order_observations(self.public, self.sequence, self.segments, self.width)
        counts = counts_for(roles, origins, orders)
        if methods:
            counts.update(methods["populations"])
        require(roles["totals"]["actions"] == summary["actions"], "missing role evidence")
        return dict(relations=dict(version=1, game=summary["game"], last_prefix=summary["last_prefix"],
                                   roles=roles, origins=origins, orders=orders, counts=dict(counts),
                                   rates=reviewed_rates(counts), prediction_gain=None, control_gain=None))


def relation_batch(rows):
    totals = Counter()
    if not any("relations" in row["health"] for row in rows):
        return {}
    compare_methods = any("read_methods" in row["health"] for row in rows)
    for row in rows:
        report = row["health"].get("relations")
        require(report and report["game"] == row["game"] and report["version"] == 1
                and report["last_prefix"] == row["receipts"]["last_prefix"]
                and report["control_gain"] is None and report["prediction_gain"] is None,
                "inconsistent relation scope or unsupported gain")
        role, origin, order = report["roles"], report["origins"], report["orders"]
        actions = row["health"]["actions"]
        require(len(role["rows"]) == len(origin["steps"]) == role["totals"]["actions"] == actions,
                "unmatched role/source receipts")
        seen = set()
        for step, (left, right) in enumerate(zip(role["rows"], origin["steps"], strict=True), 1):
            require(left["step"] == step and left["event"] not in seen and
                    all(left[k] == right[k] for k in ("step", "event", "command", "segment", "before", "receipt")),
                    "mixed source and role events")
            seen.add(left["event"])
        counts = counts_for(role, origin, order)
        if compare_methods:
            from scripts.v22_read_health import match_methods
            methods = row["health"].get("read_methods")
            require(methods is not None and methods["last_prefix"] == report["last_prefix"],
                    "missing or foreign read method review")
            signed = [dict(step, action=action(binding["action"]))
                      for binding, step in zip(role["rows"], origin["steps"], strict=True)]
            joined = match_methods(methods, signed, dict(game=row["game"], actions=actions,
                                                          last_prefix=report["last_prefix"]))
            require(joined == methods, "changed generator populations")
            counts.update(joined["populations"])
        require(report["counts"] == dict(counts) and report["rates"] == reviewed_rates(counts),
                "unreconciled relation denominators")
        totals.update(counts)
    return dict(relations=dict(counts=dict(totals), rates=reviewed_rates(totals),
                               control_gain=None, prediction_gain=None))

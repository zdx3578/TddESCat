"""Verify count support updates, attached projections and explicit physical prices."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from scripts.v14_public_prefix import open_public_file, read_public_file
from scripts.v22_frame_sources import ResetFrames
from scripts.v22_health import identity, require


def source_map(body):
    """One immutable witness cannot silently switch its event roots."""
    found = {}
    for table in [*body["inputs"], body["output"]]:
        def remember(witness, roots):
            require(roots == sorted(set(roots)) and found.setdefault(witness, roots) == roots,
                    f"58 ambiguous or duplicated witness source {witness}")
        if table["completion_valid"]:
            remember(table["completion_ref"], table["completion_sources"])
        for r in table["rows"]:
            if r["valid"]:
                remember(r["witness"], r["sources"])
    return found


def edits(old, new):
    """Preserve one counterexample per edit kind. All rows remain in the addressed operands."""
    left, right = old["rows"], new["rows"]
    groups = {
        "inserted": right.keys()-left.keys(),
        "removed": left.keys()-right.keys(),
        "replacements": {r for r in left.keys() & right.keys() if left[r] != right[r]},
    }
    sample = {}
    for name, keys in groups.items():
        if keys:
            key = min(keys, key=repr)
            sample[name] = dict(values=list(key), before=left.get(key), after=right.get(key))
    counts = {k: len(v) for k, v in groups.items()}
    counts.update(inspected=len(left)+len(right), appeared=len(new["values"]-old["values"]),
                  disappeared=len(old["values"]-new["values"]))
    return counts, sample


def lineage(rows):
    """Avoid recursion and give every predecessor a definite position, including equal snapshots."""
    index = {row["operation"]: row for row in rows}
    require(len(index) == len(rows), "58 repeated count operation")
    ordered, done = [], set()
    for root in sorted(index):
        chain, pending = [], set()
        current = root
        while current and current not in done:
            require(current in index and current not in pending, f"58 absent or cyclic count predecessor {current}")
            pending.add(current)
            chain.append(index[current])
            current = index[current].get("parent")
        ordered.extend(reversed(chain))
        done.update(pending)
    return ordered


class Counts:
    """Keep only immutable proof maps for this verification pass. Never retain entire decisions."""
    def __init__(self, public, dependency):
        self.public, self.dependency = Path(public), dependency
        self.frames = ResetFrames(self.public)
        self.views = {}
        self.readers = defaultdict(list)

    def on_count(self, address, rec, snapshot):
        from tests.bench.v14_program_process import checked_count_output

        require(re.fullmatch("[a-f0-9]{64}", address) and address not in self.views
                and rec["family"] == "relations" and rec["operation"] == "CountDistinct",
                "58 foreign or duplicate count capture")
        body = rec["body"]
        update = body["count_update"]
        output = None
        if update["evidence_version"] == 4:
            output = dict(checked_count_output(body), capture_cutoff=rec["cutoff"], readable=bool(body["sources"]))
        saved = {k: update[k] for k in ("change", "before_snapshot", "snapshot", "before_completion",
                                         "evidence_version", "purpose")}
        for name in ("instance", "count_dependency_version", "count_synthesis_version", "delivery",
                     "before_operation", "output_transition", "predecessor_program"):
            if name in update:
                saved[name] = update[name]
        method = body.get("count_method", {}).get("program", {}).get("ref")
        self.views[address] = dict(snapshot=snapshot, sources=source_map(body), output=output, update=saved,
                                   reset_frame=self.frames.operand(body),
                                   method=method, cutoff=rec["cutoff"], backend=body["backend"],
                                   input_sources=body["sources"], groups=len(body["inputs"][1]["rows"]),
                                   value=identity(sorted((r["values"] for r in body["output"]["rows"]), key=repr)))

    def consume(self, event, decision, check, prior):
        from scripts.v14_public_prefix import expand_public_decision, read_public_prediction
        from tests.bench.v14_program_process import checked_count_consumers

        if not (decision.get("effect_declarations") or decision.get("effect_declarations_storage")):
            return
        expanded = expand_public_decision(self.public, decision)
        # The verifier derives required operands from typed programs even if the producer
        # omitted every count link. Rejecting an offer never creates an adopted read.
        queries = expanded.get("effect_declarations", ())
        if not any(q.get("relation_reads") or q.get("output_count_reads") or q.get("joint_prediction")
                   or isinstance(q.get("expression"), dict) and q["expression"].get("kind") == "typed_before_rows"
                   for q in queries):
            return
        prediction = read_public_prediction(self.public, event["command_ref"]+".json")
        found, adopted = checked_count_consumers(self.public, expanded, check, prediction, event, prior)
        for reader, slot in sorted(found, key=repr):
            self.readers[slot[-1]].append(dict(reader=reader, port=list(slot[:-1]), event=event["event_id"],
                                               cutoff=event["before_ref"], adopted=(reader, slot) in adopted))

    def _view(self, address, sequence):
        from tests.bench.v14_program_process import checked_count_changes, checked_count_output_change

        current = self.views[address]
        snap, u, out = current["snapshot"], current["update"], current["output"]
        cutoff = current["cutoff"]
        sources = current["input_sources"]
        require(cutoff in sequence and all(ref in sequence and sequence[ref] <= sequence[cutoff] for ref in sources),
                "58 unknown or future operand")
        parent = u.get("before_operation")
        row = dict(operation=address, cutoff=cutoff, parent=parent, instance=u.get("instance"),
                   purpose=u["purpose"], method=current["method"], snapshot=u["snapshot"],
                   before=u["before_snapshot"], rows=len(snap["rows"]), groups=current["groups"],
                   sources=sources, value=current["value"], output=out and out["snapshot"],
                   support=identity(sorted([[list(k), r, current["sources"][r]]
                                            for k, r in snap["rows"].items()], key=repr)),
                   delivery=u.get("delivery"), change=u["change"], readers=self.readers.get(address, []),
                   cost=[], delta=None, witness=None)
        if current["reset_frame"]:
            row["reset_frame"] = current["reset_frame"]
        prior = self.views.get(parent)
        if u["change"] is not None and not prior:
            require(not u.get("count_dependency_version"), f"58 missing exact prior operation {parent}")
            return dict(row, status="missing_predecessor")
        snapshots = {u["snapshot"]: snap}
        if prior:
            old = prior["snapshot"]
            require(prior["cutoff"] == cutoff and prior["update"]["snapshot"] == u["before_snapshot"]
                    and u.get("predecessor_program") == prior["method"] and parent != address,
                    f"58 foreign predecessor {parent}")
            for key in prior["sources"].keys() & current["sources"].keys():
                require(prior["sources"][key] == current["sources"][key], "58 changed source for witness "+key)
            snapshots[u["before_snapshot"]] = old
            row["delta"], row["witness"] = edits(old, snap)
            for w in row["witness"].values():
                w["before_sources"] = prior["sources"].get(w["before"])
                w["after_sources"] = current["sources"].get(w["after"])
            for name, expected in row["delta"].items():
                actual = u["change"].get(name)
                require(type(actual) is int and actual == expected,
                        f'58 {name} expected {expected} got {actual} at {row["witness"].get(name)}')
        status = checked_count_changes(u, current["backend"], snapshots)
        if out and out["transition"]:
            require(prior and prior["output"] and out["transition"]["operation"] == parent,
                    "58 foreign output transition")
            require(checked_count_output_change(out, {parent: prior["output"]}, {parent}) ==
                    "recomputed_output_transition", "58 unsealed output transition")
        if not sources:
            status = "missing_sources"
        elif u.get("count_synthesis_version") != 2:
            status = "missing_delivery"
        return dict(row, status=status)

    def collect(self, sequence, actions):
        """Use the shared pass when present. Read headers for omissions, projections and physical prices."""
        from tests.bench.v14_program_process import checked_count_projection, checked_count_snapshot, checked_count_unresolved
        from tests.bench.v18_query_costs import checked_query_costs

        folder = Path("learning/operations")
        refs, costs, markers, projections, present = defaultdict(dict), [], [], [], set()
        for path in sorted((self.public / folder).glob("*.json")):
            ref = path.stem
            if ref in self.views:
                present.add(ref)
                continue
            with open_public_file(self.public, folder / path.name) as (stream, _):
                head = stream.peek(100)
                if head.startswith(b'{"family":"') and not head.startswith((b'{"family":"query_cost",',
                        b'{"family":"relations","operation":"CountDistinct',
                        b'{"family":"relations","operation":"Project"')):
                    continue
                raw = stream.read()
            rec = json.loads(raw)
            family, op, cutoff = rec["family"], rec["operation"], rec["cutoff"]
            if family != "query_cost" and (family != "relations" or op not in
                    ("CountDistinct", "CountDistinctUnresolved", "Project")):
                continue
            if rec.get("status") in ("sample_limit", "omitted_size"):
                if op.startswith("CountDistinct"):
                    markers.append(dict(cutoff=cutoff, operation=ref, kind=op, reason=rec["status"]))
                continue
            require(ref == sha256(raw).hexdigest() and cutoff in sequence, "58 foreign operation "+ref)
            body = rec["body"]
            if family == "query_cost":
                idx = refs[body["generation"]]
                ordinal = body["ordinal"]
                require(type(ordinal) is int and ordinal > 0 and ordinal not in idx, "58 duplicate cost ordinal")
                idx[ordinal] = ref, op
                if op == "count_distinct":
                    costs.append((ref, body, cutoff))
            elif op == "Project":
                if "count_delta" in body:
                    projections.append((ref, body, cutoff))
            elif "count_update" in body:
                self.on_count(ref, rec, checked_count_snapshot(body, required_version=self.dependency))
                present.add(ref)
            elif "count_method" in body:
                checked_count_unresolved(body)
                markers.append(dict(cutoff=cutoff, operation=ref, reason=body["count_method"]["reason"]))
            else:
                markers.append(dict(cutoff=cutoff, operation=ref, reason="missing_proof"))
        require(present == self.views.keys() and self.readers.keys() <= present, "58 unbound operation or reader")

        @lru_cache(maxsize=8)
        def original(ref, *, kinds=None):
            require(re.fullmatch("[a-f0-9]{64}", ref), "58 invalid operation reference")
            raw = read_public_file(self.public, folder / (ref+".json"))[0]
            record = json.loads(raw)
            require(sha256(raw).hexdigest() == ref and (not kinds or record["family"] == "relations"
                    and record["operation"] in kinds), "58 foreign operation price")
            return record["body"], record["cutoff"]

        tables = {}
        for ref in sorted(present):
            try:
                tables[ref] = self._view(ref, sequence)
            except (KeyError, TypeError, IndexError, ValueError) as exc:
                raise ValueError(f"58 {self.views[ref]['cutoff']} {ref}: {exc}") from exc
        self.views.clear()
        for ref, body, cutoff in projections:
            checked_count_projection(body, cutoff, original, sequence)
            parent = body["count_delta"]["parent"]
            table = tables[parent["current"]]
            require(table["cutoff"] == cutoff and parent["before"] == table["parent"],
                    "58 projection lost its preceding proof")
            table.setdefault("projections", []).append(ref)
        shared = []
        if costs or any(t["delta"] for t in tables.values()):
            outputs = {("count_distinct", t["cutoff"], address) for address, t in tables.items() if t["readers"]}
            report = checked_query_costs(self.public, refs, original, actions, sequence, outputs)
            for g in (report or {}).get("generations", ()):
                shared.append({k:g[k] for k in ("generation", "calls", "root", "publication_ns")})
            for ref, body, cutoff in costs:
                sample, detail = body["sample"], body["detail"]
                table = tables.get(detail["operation"])
                if body["generation"] in refs or not table:
                    markers.append(dict(cutoff=cutoff, operation=ref,
                                        reason="unpublished_cost" if table else "unavailable_cost_operand"))
                    continue
                phases = {x["name"]: x["ns"] for x in sample["phases"]}
                table["cost"].append(dict(ref=ref, generation=body["generation"], ordinal=body["ordinal"],
                    wall_ns=sample["wall_ns"], acquire_delta_ns=phases.get("acquire_delta"),
                    reference_ns=phases.get("reference"), isolation_ns=phases.get("isolation"),
                    search=detail.get("key_search")))
        return lineage(tables.values()), markers, shared


def verify_fixture(path):
    """Independent, isolated replay of Julia stage order, paid work, deletion and restart."""
    from scripts.v22_proof_replay import grounded

    fixture = json.loads(Path(path).read_bytes())
    require(fixture["version"] == 1 and type(fixture["version"]) is int, "58 fixture version")
    with TemporaryDirectory() as temp:
        public = Path(temp)
        for name, payload in fixture["records"].items():
            require(re.fullmatch(r"(operations|compression|compression-publication)/[0-9a-f]{64}\.json", name),
                    "58 unexpected fixture member")
            target = public / "learning" / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(payload.encode())
        refs = dict(inventory=1, old=2, new=3, frame=4)
        tables, markers, shared = Counts(public, 2).collect(refs, {})
    calls = fixture["calls"]
    stages = ["initial", "replace", "delete_first", "restart", "insert", "unchanged"]
    require([c["stage"] for c in calls] == stages and not markers and len(tables) == len(calls)
            and len(shared) == 1 and shared[0]["calls"] == 6, "58 incomplete fixture")
    tables.sort(key=lambda t: t["cost"][0]["ordinal"])
    results = []
    for i, (table, call) in enumerate(zip(tables, calls, strict=True)):
        require(len(table["cost"]) == 1 and table["operation"] == call["operation"]
                and table["output"] == call["output"] and table["sources"] == call["sources"]
                and table["rows"] == call["supports"] == [3,3,2,2,3,3][i]
                and table["value"] == tables[0]["value"] and table["delivery"]["available"]
                and table["parent"] == (None if i in (0,3) else tables[i-1]["operation"]),
                "58 replaced fixture input, output or parent at "+call["stage"])
        sample = table["cost"][0]
        delta = table["delta"]
        if i in (1,2,4,5):
            expected = {1:"replacements", 2:"removed", 4:"inserted"}.get(i)
            require(delta and all(delta[k] == int(k == expected) for k in
                    ("inserted","removed","replacements","appeared","disappeared"))
                    and (not expected or table["witness"][expected]["values"] == [1,7,1]),
                    "58 different source edit")
        results.append(dict(stage=call["stage"], operation=table["operation"], status=table["status"],
                            delta=delta, delivery=table["delivery"], **sample))
    require(tables[2]["output"] == tables[3]["output"] and tables[2]["support"] == tables[3]["support"]
            and tables[1]["support"] != tables[0]["support"], "58 stale recovered support")
    proof = fixture["proof"]
    graph = dict(left=([], [["anchor"],["right"]]), right=([], [["left"]]),
                 reader=(["left"], []), other=([], [["right"],["external"]]))
    live = grounded(set(proof["roots"])-set(proof["withdrawn"]), graph)
    require(proof["roots"] == ["anchor","external"] and proof["withdrawn"] == ["anchor"]
            and proof["invalid"] == proof["recovered"] == sorted((graph.keys()-live) | {"anchor"}),
            "58 rootless cycle recovered")
    changes = [r for r in results if r["delta"]]
    paired = [r for r in changes if r["reference_ns"] is not None]
    measured = dict(rebuildable=len(changes), exact=len(changes),
                    scanned_rows=sum(r["delta"]["inspected"] for r in changes),
                    rebuilt=sum(r["delivery"]["rebuilt"] for r in changes),
                    carried=sum(r["delivery"]["carried"] for r in changes),
                    wall_ns=sum(r["wall_ns"] for r in changes),
                    acquire_delta_ns=sum(r["acquire_delta_ns"] for r in changes),
                    paired_prices=len(paired), reference_ns=sum(r["reference_ns"] for r in paired),
                    isolation_ns=sum(r["isolation_ns"] for r in paired))
    return dict(version=1, scope="isolated", operations=results, shared=shared, invalid=proof["invalid"],
                counts=dict(Counter(t["status"] for t in tables)), measured=measured,
                control_gain=None, net_savings_ns=None)


if __name__ == "__main__":
    import sys
    print(json.dumps(verify_fixture(sys.argv[1]), ensure_ascii=False, indent=2))

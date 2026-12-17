"""Independent checkpoint census. Only graph slots are counted as physical nodes.

Run with python -m tests.bench.v19_checkpoint_growth PUBLIC [--steps 5 17 23].
The head is pinned before reading any data. Only differing pages and their
required bases are decoded, even if another checkpoint commits during the audit.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v19_cognitive_pages import decoded_page, require
from tests.bench.v18_checkpoint_costs import ROOT, checked_pages, natural

SEALED = {"PublicObservation", "PublicEffects", "RelationSample", "FrozenReceiptClaims", "SharedReceiptClaims"}
BITS = {"Window", "VisualField", "VisualValue", "RelationHistoryScope", "ContactGuard", "Parameter",
        "DestinationColor", "TransientColor", "RecentAction"}
BODY = ("anchor", "negatives", "path", "literals", "cover")
COVER = ("status", "selected", "requirements", "deletion", "unresolved")
SUFFIX = {("numeric_cover",), ("cover_only", "numeric_cover")}


def slot(cell):
    if isinstance(cell, list) and len(cell) == 2 and cell[0] == "ref":
        require(type(cell[1]) is int and cell[1] > 0, "Invalid cognitive slot")
        return cell[1]
    return 0


def children(row):
    """Preserve repeated edges. Inline ordinals and packed row numbers are not references."""
    kind = row[0]
    if kind == "named":
        if len(row[1]) == 2 and type(row[1][1]) is int:
            yield slot(row[1])
        columns = row[2],
    elif kind in ("struct", "set", "proof_column", "read_column"):
        columns = row[2],
    elif kind == "tuple":
        columns = row[1],
    elif kind == "array":
        columns = [row[3]] if isinstance(row[3], list) else ()
    elif kind in ("dict", "scalar_work"):
        columns = row[-1]
    elif kind in ("dependency_index", "associations"):
        columns = row[1:4],
    elif kind == "knowledge_orders":
        return
    elif kind == "answer_map":
        columns = row[1:2],
    elif kind == "digest_pairs":
        columns = row[4],
    elif kind == "scalar_claims":
        columns = row[1:4] + row[5:]
    else:
        raise ValueError(f"Unsupported cognitive slot kind {kind}")
    for col in columns:
        for value in col:
            if (j := slot(value)):
                yield j


class Snapshot:
    def __init__(self, manifest, blob, previous=None):
        self.data = manifest
        self.g = g = manifest["graph"]
        self.stats = manifest["changes"]
        self.types = [None, *json.loads(blob(g["types"]))]
        width, size = g["page_size"], g["nodes"]
        self.root = slot(g["root"])
        require(self.root and width in (128, 1024) and natural(size)
                and len(g["pages"]) == (size + width - 1) // width, "Invalid cognitive page directory")
        self.rows, self.edges = [None], [None]
        self.labels = {}
        self.decoded = 0
        blocks = {}
        for p, descriptor in enumerate(g["pages"]):
            start, count = p * width + 1, min(width, size - p * width)
            if (previous and previous.g["page_size"] == width and count == min(width, len(previous.rows) - start)
                    and previous.g["pages"][p] == descriptor):
                self.rows.extend(previous.rows[start:start + count])
                self.edges.extend(previous.edges[start:start + count])
                continue
            rows = decoded_page(descriptor, blob, blocks)
            require(len(rows) == count, "Truncated checkpoint page")
            self.decoded += 1
            for j, row in enumerate(rows, start):
                if previous and j < len(previous.rows) and previous.rows[j] == row:
                    self.rows.append(previous.rows[j])
                    self.edges.append(previous.edges[j])
                else:
                    self.rows.append(row)
                    self.edges.append(None)
        self.live = set()
        self.read_columns = set()
        pending = [self.root]
        while pending:
            j = pending.pop()
            if j in self.live:
                continue
            require(0 < j <= size and self.rows[j], "Reachable cognitive slot missing")
            self.live.add(j)
            if self.rows[j][0] == "read_column":
                self.read_columns.add(j)
            if self.edges[j] is None:
                self.edges[j] = tuple(children(self.rows[j]))
            pending.extend(self.edges[j])
        require(natural(self.stats["reachable"]) and len(self.live) == self.stats["reachable"],
                "Incorrect reachable slot count")
        self.run = self.field(self.root, "run")
        self.state = self.field(self.run, "state")
        self.work = self.field(self.run, "intervention")
        self.ticket = self.field(self.work or self.run, "ticket")
        self.forecasts = self.field(self.field(self.ticket, "item"), "forecasts")

    def kind(self, j):
        row = self.rows[j]
        return self.types[row[1]][1] if row[0] == "struct" else row[0]

    def names(self, j):
        require(j and self.rows[j][0] == "named", "Expected a named checkpoint record")
        keys = self.rows[j][1]
        if len(keys) == 2 and type(keys[1]) is int:
            ref = slot(keys)
            if ref not in self.labels:
                labels = self.rows[ref]
                require(labels[0] == "tuple" and all(v[0] == "symbol" for v in labels[1]),
                        "Invalid checkpoint field order")
                self.labels[ref] = tuple(v[1] for v in labels[1])
            keys = self.labels[ref]
        require(len(keys) == len(self.rows[j][2]), "Missing checkpoint field values")
        return tuple(keys)

    def value(self, j, name):
        if j and self.rows[j][0] == "named":
            names = self.names(j)
            if name in names:
                return self.rows[j][2][names.index(name)]

    def field(self, j, name):
        return slot(self.value(j, name))

    def leaf(self, j):
        r = self.rows[j]
        if r[0] == "array" and len(r[2]) == 1 and self.types[r[1]] in (["type", "Int64"], ["type", "String"]):
            label = self.types[r[1]][1]
            expected = int if label == "Int64" else str
            require(r[2] == [len(r[3])] and all(type(x) is expected for x in r[3]), "Incorrect scalar leaf")
            return label, tuple(r[3])

    def held(self, groups):
        """Intersect owner sets at joins. A bit survives only when *every* root path crosses that group."""
        markers = Counter()
        for i, heads in enumerate(groups.values()):
            for j in heads:
                markers[j] |= 1 << i
        masks, pending = [-1] * len(self.rows), [(self.root, 0)]
        while pending:
            j, carried = pending.pop()
            mask = masks[j] & (carried | markers.get(j, 0))
            if mask != masks[j]:
                masks[j] = mask
                pending.extend((k, mask) for k in self.edges[j])
        buckets = {1 << i: set() for i in range(len(groups))}
        for j in self.live:
            rest = masks[j]
            while rest:
                low = rest & -rest
                buckets[low].add(j)
                rest ^= low
        return {name: buckets[1 << i] for i, name in enumerate(groups)}

    def reader_counts(self, knowledge):
        if not knowledge or self.kind(knowledge) != "OnlineKnowledge":
            return {}
        dependency = self.rows[slot(self.rows[knowledge][2][22])]
        if dependency[0] != "dependency_index":
            return {}
        readers, _, owners = (self.rows[slot(v)][2] for v in dependency[1:4])
        backward = {(src, target) for src, bucket in readers for target in self.rows[slot(bucket)][2]}
        kinds = Counter()
        direct = set()
        for name, ref in owners:
            authority = slot(ref)
            kind = self.value(self.field(authority, "origin"), "kind")
            kinds[kind[1] if isinstance(kind, list) else str(kind)] += 1
            row = self.rows[self.field(authority, "reads")]
            direct.update((src, name) for src in row[2 if row[0] == "read_column" else 3])
        # Plan edges can be independent of the published owner declarations.
        return dict(declarations=len(owners), by_origin=kinds, reader_keys=len(readers),
                    registered_reads=len(direct), reader_edges=len(backward),
                    missing=len(direct - backward), other_edges=len(backward - direct))

    def label(self, j):
        kind = self.kind(j)
        r = self.rows[j]
        if kind == "tuple" and all(isinstance(x, list) and x[0] == "symbol" for x in r[1]):
            return "fields(" + ",".join(x[1] for x in r[1][:6]) + ")"
        if kind == "named":
            return "named(" + ",".join(self.names(j)[:6]) + ")"
        if kind in ("array", "proof_column", "read_column"):
            t = self.types[r[1]]
            return kind + ":" + (t[1] if len(t) > 1 and isinstance(t[1], str) else t[0])
        return kind

    def source_profile(self, seen, added, changed):
        groups = {"numerical_tables": set(), "guard_search": set(), "dependencies": set(),
                  "construction_bank": set(), "forecasts": {self.forecasts} - {0}}
        names = {"GuardSearch": "guard_search", "dependency_index": "dependencies",
                 "RelationConstructionBank": "construction_bank"}
        incoming = Counter()
        most_children = []
        rows = proof_uses = 0
        bodies = set()
        for j in self.live:
            incoming.update(self.edges[j])
            if len(self.edges[j]) >= 32:
                most_children.append((len(self.edges[j]), j))
            kind = self.kind(j)
            if kind == "ScalarFrontier":
                groups["numerical_tables"].add(slot(self.rows[j][2][9]))
            if kind in names:
                groups[names[kind]].add(j)
        for j in groups["numerical_tables"]:
            table = self.rows[j]
            if table[0] == "scalar_claims":
                suffixes = [0] + [self.field(slot(ref), "numeric_cover") for ref in table[3]]
                rows += len(table[4])
                for _, _, i in table[4]:
                    if (body := suffixes[i]):
                        bodies.add(body)
                        proof_uses += 1
            else:
                require(table[0] == "dict", "Unrecognized scalar frontier")
                rows += len(table[2])
                for _, ref in table[2]:
                    if (body := self.field(slot(ref), "numeric_cover")):
                        bodies.add(body)
                        proof_uses += 1
        groups["proof_bodies"] = bodies
        for j in groups["construction_bank"]:
            names = ("tasks", "queue", "roles", "evaluations", "scenes", "joint", "observations", "omissions")
            for name, ref in zip(names, self.rows[j][2]):
                groups.setdefault("bank_" + name, set()).add(slot(ref))
        knowledge = self.field(self.state, "knowledge")
        if knowledge and self.kind(knowledge) == "OnlineKnowledge":
            for name, k in (("active", 1), ("observed", 2), ("feedback", 16), ("read_index", 22)):
                groups[name] = {slot(self.rows[knowledge][2][k])}
        exclusive = {}
        for name, scope in self.held(groups).items():
            exclusive[name] = dict(roots=len(groups[name]), reachable=len(scope), examined=len(scope & seen),
                                   new_slots=len(scope & added), unchanged_slots=sum(
                                       k in seen and k not in added and k not in changed for k in scope))
        return dict(physical_edges=incoming.total(), claim_rows=rows, proof_uses=proof_uses,
                    exclusive_nonadditive=exclusive, readers=self.reader_counts(knowledge),
                    most_children=[dict(slot=j, references=n, unique=len(set(self.edges[j])), kind=self.label(j))
                                   for n, j in sorted(most_children, reverse=True)[:6]],
                    most_read=[dict(slot=j, incoming=n, kind=self.label(j)) for j, n in incoming.most_common(6)])


def forecast_alias(old, new):
    """Verify the original decision and vector identity, not just equal group counts."""
    if not old or not new.work or not new.forecasts or new.forecasts != old.forecasts:
        return 0
    anchor = (new.data.get("cognitive_progress") or {}).get("open", {}).get(new.data["event"])
    if not anchor or new.value(new.ticket, "kind") != ["symbol", "action"]:
        return 0
    if old.stats["phase"] == "dispatch":
        if new.data["parent"] != anchor["dispatch"]:
            return 0
    else:
        prior = (old.data.get("cognitive_progress") or {}).get("open", {}).get(new.data["event"])
        if not prior or prior["dispatch"] != anchor["dispatch"]:
            return 0
    if not (new.value(new.ticket, "decision_sha256") == anchor["decision"]
            == old.value(old.ticket, "decision_sha256")):
        return 0
    j = new.forecasts
    if new.rows[j] != old.rows[j] or new.rows[j][0] != "array":
        return 0
    groups = new.edges[j]
    if not all(new.rows[k] == old.rows[k] and new.field(k, "claims") and
               new.kind(new.field(k, "claims")) in {"FrozenReceiptClaims", "SharedReceiptClaims"} for k in groups):
        return 0
    return len(groups)


def replay(old, new, full):
    """Repeat the writer's visit policy without materializing Julia values."""
    prior = old.live if old and not full else set()
    stable = set()
    writers = new.stats.get("writers")
    if writers is not None and prior and new.data["event"] == old.data["event"]:
        stable = {new.field(new.state, name) for name in new.names(new.state) if name not in writers}
    forecasts = 0 if full or "incremental" not in new.stats else forecast_alias(old, new)
    if forecasts:
        stable.add(new.forecasts)
    rows = new.rows
    closed, pending_close = set(), set()
    actions, readers = set(), set()

    def frozen(cell):
        if cell is None or type(cell) in (int, bool, str):
            return True
        if not (k := slot(cell)):
            return isinstance(cell, list) and len(cell) == 2 and cell[0] == "symbol"
        if k in closed:
            return True
        require(k not in pending_close, "Cycle in a frozen read column")
        row = rows[k]
        if row[0] not in ("read_column", "named", "tuple"):
            return False
        pending_close.add(k)
        valid = all(map(frozen, row[-1]))
        pending_close.remove(k)
        if valid:
            closed.add(k)
        return valid

    def action_of_reader(j):
        if new.names(j) != ("origin", "reads", "watches", "proofs"):
            return 0
        origin = new.field(j, "origin")
        if new.value(origin, "kind") != ["symbol", "effect_adjudication"]:
            return 0
        for name, expected in (("reads", "String"), ("watches", "NamedTuple"), ("proofs", "String")):
            col = rows[new.field(j, name)]
            if col[0] != "read_column" or new.types[col[1]] != ["type", expected]:
                return 0
        action = new.field(origin, "action")
        if not action or rows[action][0] != "dict" or any(type(v) is not int for _, v in rows[action][2]):
            return 0
        if new.types[rows[action][1]][2][0] != ["type", "String"]:
            return 0
        return action if all(frozen(new.value(origin, name)) for name in new.names(origin) if name != "action") else 0

    for j in new.read_columns:
        r = rows[j]
        element = new.types[r[1]]
        require((j not in prior or r is old.rows[j]) and element in (["type", "String"], ["type", "NamedTuple"])
                and all(isinstance(v, str) if element[1] == "String"
                        else slot(v) and rows[slot(v)][0] == "named" for v in r[2])
                and frozen(["ref", j]), "Mutable or malformed receipt column")

    def atom(x):
        return (x is None or type(x) in (int, bool, str) or
                isinstance(x, list) and (x[0] == "symbol" or x[0] == "number"
                                         and new.types[x[1]][1] in ("UInt8", "Float64")))

    def bits(x):
        if x is None or type(x) in (int, bool):
            return True
        if type(x) is not list:
            return False
        if (j := slot(x)):
            return new.kind(j) in BITS or rows[j][0] in ("tuple", "named") and all(map(bits, rows[j][-1]))
        return x[0] in ("enum", "char") or x[0] == "number" and new.types[x[1]][1] not in ("BigInt", "BigFloat")

    seen, skipped, suffixes = set(), set(), set()
    hits = uses = reused = vectors = 0
    pending = [new.root]
    while pending:
        j = pending.pop()
        r = rows[j]
        if r[0] == "named" and new.names(j) in SUFFIX:
            body = slot(r[2][-1])
            if body and new.names(body) == BODY and new.kind(new.field(body, "negatives")) == "proof_column":
                uses += 1
                reused += int(j in suffixes or j in prior)
                suffixes.add(j)
        if j in seen:
            continue
        if j in prior:
            if j in skipped:
                hits += 1
                continue
            kind = new.kind(j)
            immutable = kind in BITS or kind in SEALED or kind in ("proof_column", "read_column") or j in stable or j in suffixes
            if kind == "named" and (action := action_of_reader(j)):
                readers.add(j)
                actions.add(action)
                immutable = True
            if kind == "named" and new.names(j) in (BODY, COVER):
                key = "negatives" if new.names(j) == BODY else "selected"
                immutable |= new.kind(new.field(j, key)) == "proof_column"
            if kind in ("tuple", "named"):
                immutable |= all(map(atom, r[-1])) or all(map(bits, r[-1]))
            if immutable:
                skipped.add(j)
                hits += 1
                continue
            if r is old.rows[j] and new.leaf(j) is not None:
                vectors += 1
        seen.add(j)
        pending.extend(new.edges[j])
    # Mutable action maps have scalar values, hence no more references to traverse.
    seen.update(actions)
    counters = dict(sealed=hits, unchanged_vectors=vectors, proof_references=uses, proof_reuses=reused,
                    dispatch_forecasts=forecasts if new.forecasts in skipped else 0)
    inc = new.stats.get("incremental", {})
    if readers or "retained_readers" in inc or "reader_actions" in inc:
        require(natural(inc.get("retained_readers")) and natural(inc.get("reader_actions")),
                "Missing receipt reader accounting")
        counters.update(retained_readers=len(readers), reader_actions=len(actions))
    return seen, counters


def compare(old, new, *, require_incremental=False, profile=True):
    stats = new.stats
    inc = stats.get("incremental")
    require(not require_incremental or inc is not None, "Missing incremental checkpoint accounting")
    prior = old.live if old else set()
    added = new.live - prior
    changed = {j for j in new.live & prior if new.rows[j] is not old.rows[j]}
    full = bool(inc and inc.get("full_walk"))
    seen, replayed = replay(old, new, full)
    require(all(natural(stats[k]) for k in ("examined", "sealed", "unchanged_vectors"))
            and stats["examined"] == len(seen)
            and stats["sealed"] == replayed["sealed"] and stats["unchanged_vectors"] == replayed["unchanged_vectors"],
            f"Visit count mismatch at {new.data['event']} {stats['phase']}: {len(seen)} / {replayed}")
    if inc is not None:
        require(type(inc.get("full_walk")) is bool, "Invalid fallback flag")
        for name in ("new_slots", "changed_slots", "unchanged_slots", "new_leaf_slots", "new_leaf_prior_matches",
                     "proof_references", "proof_reuses", "dispatch_forecasts"):
            require(natural(inc.get(name)), f"Invalid incremental {name}")
        require(inc["new_slots"] + inc["changed_slots"] + inc["unchanged_slots"] == len(seen)
                and inc["new_leaf_prior_matches"] <= inc["new_leaf_slots"] <= inc["new_slots"]
                and inc["proof_reuses"] <= inc["proof_references"], "Overlapping incremental checkpoint counts")
    measured = dict(new_slots=len(added), changed_slots=len(changed), retired_slots=len(prior - new.live))
    if not full:
        require((added | changed) <= seen, "A changed slot was not examined")
        new_leaves = [k for j in added if (k := new.leaf(j)) is not None]
        leaves = {k for j in prior if (k := old.leaf(j)) is not None} if new_leaves else set()
        measured.update(unchanged_slots=len(seen) - len(added) - len(changed),
                        new_leaf_slots=len(new_leaves), new_leaf_prior_matches=sum(k in leaves for k in new_leaves))
        if inc is not None:
            for name, n in (measured | replayed).items():
                if name not in ("retired_slots", "sealed", "unchanged_vectors"):
                    require(inc[name] == n, f"Incremental {name} differs from the committed graph")
    return dict(event=new.data["event"], phase=stats["phase"], reachable=len(new.live), examined=len(seen),
                decoded_pages=new.decoded, reported_incremental=inc is not None,
                fallback_only=full, **measured, **replayed,
                **(new.source_profile(seen, added, changed) if profile else {}))


def audit_checkpoint_growth(public, *, steps=None, all_phases=False, require_incremental=False):
    require(steps is None or (steps and all(type(s) is int and s > 0 for s in steps)
                              and len(steps) == len(set(steps)) and not all_phases), "Invalid checkpoint selection")

    def blob(ref):
        return public_blob(public, ref)

    head = json.loads(read_public_file(public, ROOT)[0])["manifest"]
    key = head
    chain = {}
    while key:
        require(key not in chain, "Repeated checkpoint manifest")
        record = chain[key] = json.loads(blob(key))
        key = record["parent"]
    previous = prior = None
    ordinal = 0
    results = []
    for ref, data in reversed(chain.items()):
        checked_pages(data["graph"], data["changes"], prior["graph"] if prior else None)
        source = data["changes"]["phase"] == "source_semantics"
        ordinal += int(source)
        if (not all_phases and not source) or (steps is not None and (not source or ordinal not in steps)):
            prior = data
            continue
        if prior and (not previous or previous.data is not prior):
            previous = Snapshot(prior, blob, previous)
        current = Snapshot(data, blob, previous)
        result = compare(previous, current, require_incremental=require_incremental, profile=source)
        results.append(dict(manifest=ref, step=ordinal if source else None, **result))
        previous, prior = current, data
    require(steps is None or set(steps) == {r["step"] for r in results}, "Requested step absent from pinned prefix")
    return dict(head=head, manifests=len(chain), sources=ordinal, verified=len(results), checks=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--steps", nargs="+", type=int)
    group.add_argument("--all-phases", action="store_true")
    parser.add_argument("--require-incremental", action="store_true")
    print(json.dumps(audit_checkpoint_growth(**vars(parser.parse_args())), indent=2))

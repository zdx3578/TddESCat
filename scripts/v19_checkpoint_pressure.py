"""Explain checkpoint cost from public pages. Never merge two mutable identities."""
from array import array
from collections import Counter
import json

from scripts.v14_public_prefix import public_blob
from scripts.v18_numeric_dispatch import DispatchGraph, decoded_page


def answer_pressure(manifest, blob, *, followup=False):
    """One sequential decode, then mark reachable nodes using flat adjacency lists.

    A reused page can contain entries outside the current root. A dictionary
    can also be referenced from several tables or more than once in one table.
    Count physical owners and content references separately in both cases.
    """
    view = DispatchGraph(manifest["graph"], blob)
    size = view.size
    tags = bytearray([0])
    kinds = {None: 0, "answer_map": 1, "tuple": 2}
    offsets = array("Q", [0, 0])
    edges = array("Q")
    inline = {}

    def visit(v):
        if type(v) is not list:
            return
        if len(v) == 2 and v[0] == "ref" and type(v[1]) is int:
            if not 0 < v[1] <= size:
                raise ValueError("Invalid graph edge")
            edges.append(v[1])
        else:
            for member in v:
                visit(member)

    for page in view.directory:
        rows = decoded_page(page, blob, view.blocks)
        if not isinstance(rows, list) or len(rows) != min(size - len(tags) + 1, view.width):
            raise ValueError("Invalid page width")
        for row in rows:
            if row is None:
                tags.append(0)
            else:
                if type(row) is not list or not row or type(row[0]) is not str:
                    raise ValueError("Invalid checkpoint row")
                kind = row[0]
                if kind == "scalar_claims" and len(row) == 7:
                    inline[len(tags)] = (sum(type(k) is int for k in row[5]), len(row[6]))
                if kind == "answer_map":
                    if (len(row) != 2 or type(row[1]) is not list or len(row[1]) != 2
                            or row[1][0] != "ref" or type(row[1][1]) is not int):
                        raise ValueError("Invalid answer snapshot reference")
                tags.append(kinds.setdefault(kind, len(kinds)))
                visit(row)
            offsets.append(len(edges))
    root = view.root
    if (type(root) is not list or len(root) != 2 or root[0] != "ref"
            or type(root[1]) is not int or not 0 < root[1] <= size):
        raise ValueError("Invalid checkpoint root")
    # Saturate incoming counts at 2. Visiting a cyclic or shared branch twice
    # would otherwise inflate every number downstream.
    incoming = bytearray(size + 1)
    incoming[root[1]] = 1
    todo = array("Q", [root[1]])
    snapshots = Counter()
    counts = Counter()
    private_rows = private_slots = 0
    while todo:
        node = todo.pop()
        tag = tags[node]
        if tag == 0:
            raise ValueError("Reachable empty slot")
        counts[tag] += 1
        if node in inline:
            n_rows, n_slots = inline[node]
            private_rows += n_rows
            private_slots += n_slots
        start, end = offsets[node], offsets[node + 1]
        if tag == kinds["answer_map"]:
            if end != start + 1 or tags[edges[start]] != kinds["tuple"]:
                raise ValueError("Answer snapshot lost its tuple")
            snapshots[edges[start]] += 1
        for j in range(start, end):
            target = edges[j]
            if not incoming[target]:
                todo.append(target)
            if incoming[target] < 2:
                incoming[target] += 1
    total = sum(counts.values())
    if total != manifest["changes"]["reachable"]:
        raise ValueError("Checkpoint omits or duplicates reachable nodes")
    maps = counts[kinds["answer_map"]]
    aliases = sum(t == kinds["answer_map"] and n == 2 for t, n in zip(tags, incoming))
    report = dict(reachable=total, kinds={k: counts[t] for k, t in kinds.items() if counts[t]},
                answer_maps=maps, multiple_incoming_maps=aliases, ordered_snapshot_slots=len(snapshots),
                private_answer_rows=private_rows, private_palette_slots=private_slots,
                repeated_snapshot_uses=maps - len(snapshots), largest_group=max(snapshots.values(), default=0),
                dominant_repeated_answers=2 * (maps - len(snapshots)) > total)
    if followup:
        # Select only from reachable edges of this snapshot. The supervisor
        # will independently reopen the selected owners and their actual child.
        if report["dominant_repeated_answers"]:
            target = min(t for t, n in snapshots.items() if n == report["largest_group"])
            pair = []
            for node in range(1, size+1):
                if incoming[node] and tags[node] == kinds["answer_map"] and edges[offsets[node]] == target:
                    pair.append(node)
                    if len(pair) == 2:
                        break
            report["followup"] = dict(target=target, owners=pair)
        else:
            name = min(report["kinds"], key=lambda k: (-report["kinds"][k], k))
            for node in range(1, size+1):
                if not incoming[node]:
                    continue
                for j in range(offsets[node], offsets[node+1]):
                    if tags[edges[j]] == kinds[name]:
                        report["followup"] = dict(target=edges[j], owners=[node])
                        return report
            if tags[root[1]] != kinds[name]:
                raise ValueError("No reachable owner of the dominant type")
            report["followup"] = dict(target=root[1], owners=[])
    return report


def inspect_checkpoints(public, actions, steps):
    """Tie the census to the exact source-phase record used in the cost profile."""
    if len(set(steps)) != len(steps) or any(type(i) is not int or not 1 <= i <= len(actions) for i in steps):
        raise ValueError("Unknown or repeated checkpoint step")
    results = []
    for step in steps:
        row = actions[step - 1]
        head = row["checkpoints"]["source_semantics"]
        manifest = json.loads(public_blob(public, head["manifest"]))
        if (manifest["event"] != row["event"] or manifest["changes"]["phase"] != "source_semantics"
                or any(head[k] != manifest["changes"][k] for k in ["reachable", "examined"])):
            raise ValueError("Changed source checkpoint")
        evidence = answer_pressure(manifest, lambda ref: public_blob(public, ref))
        results.append(dict(step=step, event=row["event"], manifest=head["manifest"], **evidence))
    return results

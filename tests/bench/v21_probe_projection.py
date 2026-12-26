"""Project the pending prediction queues from a committed, read-only cognitive graph."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import resource
import time

from scripts.v19_cognitive_pages import decoded_page, require


def project(public, dispatch, output, limit=None):
    start = time.monotonic()
    manifest = json.loads((public / "learning/cognitive-journal" / dispatch).read_bytes())["manifest"]

    def blob(h):
        data = (public / "blobs" / h).read_bytes()
        require(sha256(data).hexdigest() == h, "altered blob")
        return data

    graph = json.loads(blob(manifest))["graph"]
    width, total = graph["page_size"], graph["nodes"]
    types = json.loads(blob(graph["types"]))
    blocks = {}

    @lru_cache(maxsize=48)
    def page(index):
        if len(blocks) > 12:
            blocks.clear()
        return decoded_page(graph["pages"][index], blob, blocks)

    def at(k):
        require(0 < k <= total, "outside graph")
        return page((k-1)//width)[(k-1) % width]

    def ref(x):
        require(isinstance(x, list) and len(x) == 2 and x[0] == "ref", "not a node reference")
        return x[1]

    @lru_cache(maxsize=16384)
    def fields(k):
        tag, values = at(k)
        require(tag == "tuple", "missing field list")
        return tuple(item[1] for item in values)

    @lru_cache(maxsize=32768)
    def shared(i):
        visited = set()
        return material(i, visited), frozenset(visited)

    def expand(x, nodes):
        if not isinstance(x, list):
            return x
        i = ref(x)
        if i <= pos * width:
            data, visited = shared(i)
            nodes.update(visited)
            return data
        return material(i, nodes)

    def material(i, nodes):
        nodes.add(i)
        row = at(i)
        if row[0] == "tuple":
            return {"__tuple__": [expand(v, nodes) for v in row[1]]}
        if row[0] == "dict":
            require(not any(k == "__tuple__" for k, _ in row[2]), "reserved vocabulary key")
            return {k: expand(v, nodes) for k, v in row[2]}
        if row[0] != 'array' or row[2] != [len(row[3])]:
            raise ValueError((i, str(row)[:175]))
        return [expand(v, nodes) for v in row[3]]

    def intern(obj, table):
        value = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        key = sha256(value.encode()).hexdigest()
        require(table.setdefault(key, value) == value, "ambiguous vocabulary")
        return key

    def field_names(keys):
        return fields(ref(keys)) if len(keys) == 2 and keys[0] == "ref" else tuple(keys)

    ft = 1 + types.index(["type", "RelationConstructionFrontier"])
    names = ("signature", "library", "program", "prediction_probe")
    probes, catalogs, owners, fronts = {}, {}, {}, {}
    groups, stats, projections = Counter(), Counter(), Counter()
    late = set()

    def visit_queue(k, row):
        require(row[0] == "array", "bad stored action queue")
        parent, family = owners[k]
        selected = []
        for j in row[3]:
            r = at(ref(j))
            if r[0] != "named" or len(r[2]) != 4 or field_names(r[1]) != names:
                stats["other"] += 1
                continue
            source = set()
            value = {name: expand(part, source) for name, part in zip(names, r[2], strict=True)}
            item = intern(value, probes)
            projections[(value["prediction_probe"], item)] += 1
            selected.append(item)
            stats["probes"] += 1
            stats["vocabulary_visits"] += len(source)
        if selected:
            require(parent in fronts, "missing queue parent")
            sig, lib = fronts[parent]
            group = intern(dict(family=family, signature=expand(sig, set()), library=expand(lib, set())), catalogs)
            groups[group, tuple(selected)] += 1
            stats["queues"] += 1

    for pos in range(min(limit or len(graph["pages"]), len(graph["pages"]))):
        if pos % 1000 == 0:
            print(pos, stats["probes"], len(probes), round(time.monotonic()-start, 2), flush=True)
        for k, row in enumerate(page(pos), pos*width+1):
            if not row:
                continue
            if row[0] == "struct" and row[1] == ft:
                fronts[k] = row[2][2:4]
            if row[0] == "named" and len(row[2]) >= 10:
                keys = field_names(row[1])
                if "family" in keys and "front" in keys and "seeds" in keys:
                    task = dict(zip(keys, row[2], strict=True))
                    if task["family"][0] == "symbol":
                        slot = ref(task["seeds"])
                        require(slot not in owners, "shared mutable task queue")
                        owners[slot] = (ref(task["front"]), task["family"][1])
                        # Incremental checkpoints can reuse an earlier slot. Its owner
                        # may occur later in the graph's physical page order.
                        if slot < k:
                            late.add(slot)
            if row[0] != "array" or not row[3] or k not in owners:
                continue
            visit_queue(k, row)
    for k in sorted(late):
        visit_queue(k, at(k))
    stats["late_queues"] = len(late)
    require(stats["probes"], "no pending structure")
    summary = dict(manifest=manifest, nodes=total, pages=len(graph["pages"]), limit=limit, counts=dict(stats),
                   programs=len({k[0] for k in projections}), images=len(probes), catalogs=len(catalogs),
                   patterns=len(groups), seconds=time.monotonic()-start, rss_kib=resource.getrusage(0).ru_maxrss)
    print(summary, flush=True)
    data = dict(summary=summary, catalogs={k: json.loads(v) for k, v in catalogs.items()},
                images={k: json.loads(v) for k, v in probes.items()},
                queues=[dict(catalog=k, images=items, count=count) for (k, items), count in groups.items()])
    with output.open("x") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("dispatch")
    parser.add_argument("output", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    project(args.public, args.dispatch, args.output, args.limit)

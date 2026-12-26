"""Check every changed antichain against an independent full recomputation."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_dimension_program import encode, identify, require
from scripts.v21_dimension_store import Library
from scripts.v21_effect_frontier import Frontier, readers


def import_effects(lib, source):
    c = lib.catalog
    inputs, operations = readers(c, settled=True)
    lib.publish()
    streams, receipts, families = {}, {}, {}
    for ordinal, row in enumerate(source):
        stream = row["stream"]
        label = stream, row["step"]
        if stream not in streams:
            streams[stream] = lib.run(str(stream), {"game": row["game"]})
        if label not in receipts:
            receipts[label] = lib.source(streams[stream], str(label[1]), label[1],
                                         dict(command=row["command"], changes=row["total"]))
        # The orbit file uses row/column coordinates. All readers use x/y.
        data = dict(origin=row["anchor"][::-1], offset=row["shift"][::-1],
                    members=sorted(p[::-1] for p in row["members"]), content=row["palette"][0],
                    substrate=row["palette"][1], capacity=row["dimensions"][0]*row["dimensions"][1])
        evaluation = c.bind({"settled_"+k: v for k, v in data.items()})
        for key in data:
            evaluation.get(inputs[key], "recall")
        records = lib.record(receipts[label], str(ordinal), {"digest": identify(row)}, evaluation)
        uid = lib.db.execute("SELECT binding FROM reading WHERE id=?", (records[inputs["offset"]],)).fetchone()[0]
        families[uid] = row["game"].split("-")[0]
    return inputs, operations, receipts, families


def checklist(index, vectors, families, keys):
    """Compress equal vectors, then exhaust the complete set of distinct pairs."""
    lookup, rows, counts, witness = {}, {}, Counter(), Counter()
    for label, values in vectors.items():
        vector = tuple(encode(values[k]) for k in keys)
        group = lookup.setdefault(vector, len(lookup))
        rows[group] = vector
        counts[group] += 1
        witness[group] |= 1 << index.ordinal[label]
    masks = Counter()
    for i, label in enumerate(index.labels):
        masks[families[label]] |= 1 << i
    answer, full, stats = {}, 0, Counter()
    for i, a in rows.items():
        deltas = Counter()
        for j, b in rows.items():
            delta = sum(1 << k for k, (u, v) in enumerate(zip(a, b, strict=True)) if u != v)
            deltas[delta] |= witness[j]
            full += 1
        for label in index.witnesses(witness[i]):
            exclude = (1 << index.ordinal[label])
            cross = masks[families[label]]
            edges = []
            for mask in (exclude, cross):
                expected = {d: labels & ~mask for d, labels in deltas.items() if labels & ~mask}
                expected = {d: labels for d, labels in expected.items()
                            if not any(x != d and x & d == x for x in expected)}
                actual = {sum(1 << keys.index(k) for k in g.different): g.records
                          for g in index.at(label, eligible=~mask)}
                require(expected == actual, "a tied or incomparable source was lost")
                edges.append(sorted(actual))
                stem = "all" if len(edges) == 1 else "external"
                stats[stem+"_multiple"] += int(len(expected) > 1)
                stats[stem+"_witnesses"] += sum(x.bit_count() for x in expected.values())
            answer[label] = [i, *edges]
    # Each saved difference identifies a complete tie class by equality and
    # inequality on this vector table, with self/family exclusion respectively.
    return dict(terms=keys, vectors=list(rows.values()), edges=sorted(answer.items())), dict(
        classes=len(rows), checked_class_pairs=full, bindings=len(vectors), **stats)


def run(factors, out):
    index = Frontier()
    reports = {}
    fingerprints = {}
    out.mkdir(exist_ok=False, parents=True)
    with Library(out/"dimensions.sqlite") as lib, gzip.open(factors) as stream:
        inputs, derived, receipts, families = import_effects(lib, map(json.loads, stream))
        basic = [inputs[k] for k in ("offset", "content", "substrate")]
        extended = basic + list(derived.values())

        def check(name, keys):
            changed = index.refresh(lib, keys)
            index.work.clear()
            table, stats = checklist(index, dict(lib.vectors(keys)), families, keys)
            fingerprints[name] = identify(table)
            reports[name] = dict(digest=fingerprints[name], update=changed, search=index.work.copy(), **stats)
            if name not in ("restored", "projected"):
                (out/(name+".json.gz")).write_bytes(gzip.compress(encode(table).encode(), mtime=0))

        check("initial", basic)
        target = lib.db.execute("SELECT source FROM binding GROUP BY source ORDER BY COUNT(*) DESC,source LIMIT 1"
                                ).fetchone()[0]
        created = lib.backfill(derived.values())
        check("extended", extended)
        lib.revise(target, True, "remove the source with most bindings")
        check("withdrawn", extended)
        lib.revise(target, False, "restore the same source")
        check("restored", extended)
        check("projected", basic)
        require(fingerprints["initial"] == fingerprints["projected"] and
                fingerprints["extended"] == fingerprints["restored"], "non-reversible neighbourhood")
        origins = [(i, v) for i, v in receipts.items() if v == target]
        summary = dict(views=reports, sources=len(receipts), grow=sum(created.values()), retracted=origins,
                       verified=lib.verify(), definitions=lib.catalog.export(), families=sorted(families.items()))
    with Library(out/"dimensions.sqlite", readonly=True) as reopened:
        require(reopened.verify() == summary["verified"], "different materialization on re-open")
    (out/"frontier.json.gz").write_bytes(gzip.compress(encode(summary).encode(), mtime=0))
    print(encode({k: v for k, v in summary.items() if k not in ("definitions", "families")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("factors", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    run(options.factors, options.output)

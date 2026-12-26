"""只读复算。枚举已结算的维度子集，按其在当前证据上的核等价关系构造商偏序。"""
import argparse
import gzip
from itertools import combinations
import json
from pathlib import Path

NAMES = ("offset", "content", "substrate", "direction", "stride", "size", "along", "across")

def kernel(rows, fields):
    codes = {}
    return tuple(codes.setdefault(tuple(row[column] for column in fields), len(codes)) for row in rows)

def factors(fine, coarse):
    projection = {}
    return all(projection.setdefault(source, target) == target
               for source, target in zip(fine, coarse, strict=True))

def analyze(path):
    with gzip.open(path) as stream:
        data = json.load(stream)
    rows = data["vectors"]
    assert {entry[0] for _, entry in data["edges"]} == set(range(len(rows)))
    width = len(data["terms"])
    assert width in (3,8) and all(len(row)==width for row in rows)
    classes, names = {}, {}
    for count in range(width + 1):
        for fields in combinations(range(width), count):
            partition = kernel(rows, fields)
            classes.setdefault(partition, []).append(fields)
            names[fields] = partition
    partitions = list(classes)
    successors = {source:{target for target in range(len(partitions))
                          if source!=target and factors(fine, partitions[target])}
                  for source,fine in enumerate(partitions)}
    covers = {source:upper.difference(*(successors[mid] for mid in upper))
              for source,upper in successors.items()}
    for source, direct in covers.items():
        seen, waiting = set(), list(direct)
        while waiting:
            target = waiting.pop()
            if target not in seen:
                seen.add(target)
                waiting.extend(covers[target])
        assert seen==successors[source] and source not in seen
    adequate = classes[names[tuple(range(width))]]
    minimal = [[NAMES[column] for column in fields] for fields in adequate
               if not any(set(other) < set(fields) for other in adequate)]
    result = dict(bindings=len(data["edges"]), vectors=len(rows), subsets=len(names),
                  distinct=len(classes), redundant=len(names)-len(classes),
                  comparable=sum(map(len,successors.values())), covers=sum(map(len,covers.values())),
                  minimal_full_separators=minimal,
                  single_classes={NAMES[col]:len(set(names[(col,)])) for col in range(width)})
    if width == 8:
        direction, stride = names[(3,)], names[(4,)]
        result["offset_equals_direction_and_stride"] = names[(0,)] == names[(3,4)]
        result["direction_stride_incomparable"] = not factors(direction, stride) and not factors(stride, direction)
        result["offset_immediate_coarsenings"] = [[NAMES[field] for field in classes[partitions[target]][0]]
                                                  for target in sorted(covers[partitions.index(names[(0,)])])]
    return result

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("implementation",type=Path)
    args = parser.parse_args()
    folder, = (args.implementation / "docs/changelog").glob("2026-12-26-*/evidence/frontier")
    print(json.dumps({name:analyze(folder/(name+".json.gz"))
                      for name in ("initial","extended","withdrawn")},indent=2,sort_keys=True))


"""Read an archived, fully expanded diagnostic without retaining all its revision trees."""
import gzip
import hashlib
import json
from pathlib import Path
import sys

LEDGER = b'\n    "obligation_ledger": ['
START = b'\n        "revisions": '
STOP = b',\n        "prior_level_reuse": '
END = b'\n    ],\n    "assessed_queries": '


def legacy_index(stream, block=1 << 20):
    """Hash each literal revision array at its original position in the report."""
    total = 0
    content = hashlib.sha256()
    rest = bytearray()
    hashes = []
    pending = b""
    phase = 0
    digest, size = hashlib.sha256(), 0
    delimiters = ((LEDGER,), (START, END), (STOP,))
    while buf := stream.read(block):
        total += len(buf)
        content.update(buf)
        data = pending + buf
        at = 0
        while phase < 3:
            tags = delimiters[phase]
            pos, tag = min(((data.find(t, at), t) for t in tags if data.find(t, at) >= 0),
                           default=(-1, None))
            if pos < 0:
                cut = max(at, len(data) - max(map(len, tags)) + 1)
                if phase == 2:
                    digest.update(data[at:cut])
                    size += cut - at
                else:
                    rest.extend(data[at:cut])
                pending = data[cut:]
                break
            if tag == STOP:
                digest.update(data[at:pos])
                size += pos - at
                hashes.append(dict(size=size, sha256=digest.hexdigest()))
                rest.extend(str(len(hashes)-1).encode())
                rest.extend(STOP)
                phase = 1
            else:
                rest.extend(data[at:pos+len(tag)])
                if tag == START:
                    phase = 2
                    digest = hashlib.sha256()
                    size = 0
                else:
                    phase = 1 if tag == LEDGER else 3
            at = pos + len(tag)
        if phase == 3:
            pending = b""
            rest.extend(data[at:])
    if phase != 3 or not hashes:
        raise ValueError("Missing or incomplete legacy ledger")
    obj = json.loads(rest)
    for i, event in enumerate(obj["independent_verification"]["obligation_ledger"]):
        if type(event["revisions"]) is not int or event.pop("revisions") != i:
            raise ValueError("Detached legacy revision array")
        event["revision_bytes"] = hashes[i]
    if len(obj["independent_verification"]["obligation_ledger"]) != len(hashes):
        raise ValueError("Unexpected legacy revision array")
    return dict(size=total, sha256=content.hexdigest(), report=obj)


def save_index(source, target):
    with gzip.open(source, "rb") as stream:
        result = legacy_index(stream)
    rows = result["report"]["independent_verification"]["obligation_ledger"]
    print("source", result["size"], result["sha256"], "rows", len(rows),
          "revision_bytes", sum(row["revision_bytes"]["size"] for row in rows))
    with gzip.open(target, "xt", compresslevel=2) as stream:
        json.dump(result, stream, ensure_ascii=False)


def pretty(value, indent):
    # Indent all lines following the first as in the original diagnostic.
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False).encode().replace(
        b"\n", b"\n" + b" " * indent)


def legacy_rows(rows, catalog, count):
    """Emit the historical bytes from a separate physical check, one batch at a time."""
    vocabulary = [pretty(term, 18) for term in catalog]

    def pairs(obj, pad):
        for i, (key, value) in enumerate(obj.items()):
            yield (b",\n" if i else b"\n") + b" " * pad + pretty(key, 0) + b": ", key, value

    def numeric(columns):
        yield b"["
        for j, slots in enumerate(columns):
            yield (b",\n" if j else b"\n") + b" " * 16 + b"["
            if any(type(k) is not int or not 1 <= k <= len(vocabulary) for k in slots):
                raise ValueError("Changed legacy term ordinal")
            for start in range(0, len(slots), 512):
                sep = b",\n" + b" " * 18
                yield (sep if start else sep[1:]) + sep.join(vocabulary[k-1] for k in slots[start:start+512])
            yield (b"\n" + b" " * 16 if slots else b"") + b"]"
        yield (b"\n" + b" " * 14 if columns else b"") + b"]"

    yield b"["
    for k, row in enumerate(rows):
        yield (b",\n" if k else b"\n") + b" " * 10
        if k >= count:
            yield pretty(row, 10)
            continue
        yield b"{"
        for key, label, obj in pairs(row, 12):
            yield key
            if label not in ("parent_meaning", "replacement_meaning"):
                yield pretty(obj, 12)
                continue
            yield b"{"
            for name, column, value in pairs(obj, 14):
                yield name
                if column == "numeric":
                    yield from numeric(value["slots"])
                else:
                    yield pretty(value, 14)
            yield b"\n" + b" " * 12 + b"}"
        yield b"\n" + b" " * 10 + b"}"
    yield (b"\n" + b" " * 8 if rows else b"") + b"]"


def check_rows(public, event):
    source = event.get("revision_source")
    rows = event["revisions"]
    if source is None:
        return legacy_rows(rows, [], 0)
    command = event["command"]
    if not command.startswith("c") or not command[1:].isdecimal():
        raise ValueError("Invalid command")
    raw = (public/"checks"/(command + ".json")).read_bytes()
    if hashlib.sha256(raw).hexdigest() != source["check_sha256"] or source["format"] != "checked-revision-rows/v1":
        raise ValueError("Different revision source")
    from scripts.v14_public_prefix import restore_revision_columns
    check = restore_revision_columns(json.loads(raw))
    originals = check["revisions"]
    n = len(originals)
    if type(source["count"]) is not int or not 0 < n == source["count"] <= len(rows):
        raise ValueError("Missing source revision")
    for row, header in zip(originals, rows[:n], strict=True):
        fields = {k: v for k, v in row.items() if k not in ("parent_meaning", "replacement_meaning")}
        if fields != header or row["event_ref"] != event["event"]:
            raise ValueError("Changed revision order")
    return legacy_rows([*originals, *rows[n:]], check["revision_terms"]["terms"], n)


def compare(index, fresh, public):
    old = index["report"]["independent_verification"]
    new = fresh["independent_verification"]
    result = {"events": 0, "rows": 0, "bytes": 0, "linked": 0}
    for a, b in zip(old["obligation_ledger"], new["obligation_ledger"], strict=True):
        if a["event"] != b["event"] or a["command"] != b["command"]:
            raise ValueError("Different ledger event")
        digest = hashlib.sha256()
        count = 0
        for block in check_rows(public, b):
            digest.update(block)
            count += len(block)
        if dict(size=count, sha256=digest.hexdigest()) != a["revision_bytes"]:
            raise ValueError("Different historical revision bytes at " + b["command"])
        left = {k: v for k, v in a.items() if k != "revision_bytes"}
        right = {k: v for k, v in b.items() if k not in ("revision_source", "revisions")}
        if left != right:
            raise ValueError("Different obligation fields at " + b["command"])
        result["events"] += 1
        result["rows"] += len(b["revisions"])
        result["bytes"] += count
        result["linked"] += "revision_source" in b
    result["other_differences"] = sorted(k for k in set(old) | set(new) if k != "obligation_ledger"
                                         and (k not in new or k not in old or old[k] != new[k]))
    return result


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    if len(sys.argv) == 3:
        save_index(Path(sys.argv[1]), Path(sys.argv[2]))
    else:
        with gzip.open(sys.argv[1]) as source, gzip.open(sys.argv[2]) as fresh:
            print(json.dumps(compare(json.load(source), json.load(fresh), Path(sys.argv[3])), sort_keys=True))

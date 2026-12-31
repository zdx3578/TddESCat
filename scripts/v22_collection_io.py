"""Bounded-memory publication and verification of the four original V22 collection documents."""
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re

from scripts.v14_public_prefix import open_public_file, read_public_file

CHUNK = 1 << 20
ESCAPED = re.compile(r"[^\x00-\x7e]+")
MARKER = b'\n  "collection_rows": '
HEALTH_MEMBER = b',\n  "'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def streamed(seal):
    return (seal.get("scope") == "bounded_diagnostics" and "step_health_version" in seal
            and "window_storage" in seal)


def referenced(seal):
    if "health_reference_version" not in seal:
        return False
    require(type(seal["health_reference_version"]) is int and seal["health_reference_version"] == 1
            and streamed(seal) and type(seal["step_health_version"]) is int and seal["step_health_version"] > 0
            and type(seal.get("effect_review_version")) is int and seal["effect_review_version"] == 1,
            "Invalid game health reference version")
    return True


def check_reference_contract(seal, collector=None):
    """The collecting revision, never an untrusted status, determines the on-disk format."""
    if collector is None:
        from scripts.v22_capabilities import git
        commit = seal["commit"]
        require(re.fullmatch("[0-9a-f]{40}", commit), "Unpinned collector")
        collector = git("show", commit+":scripts/v22_acceptance.py")
        require(sha256(collector).hexdigest() == seal["verifier"]["scripts"]["v22_acceptance.py"],
                "Changed collector script")
    expected = b'launch["health_reference_version"] = 1' in collector
    require(referenced(seal) == expected, "Unbound game health reference version")


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Repeated native summary field")
    return result


def table_digest(value, *, depth):
    """Hash the same sorted compact JSON as v22_health.identity without materializing the whole table."""
    require(type(depth) is int and depth >= 0, "Invalid table depth")
    digest = sha256()
    encode = json.JSONEncoder(sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode

    def emit(item, remaining):
        if remaining and isinstance(item, list):
            digest.update(b"[")
            for index, child in enumerate(item):
                if index:
                    digest.update(b",")
                emit(child, remaining-1)
            digest.update(b"]")
        elif remaining and isinstance(item, dict) and all(type(key) is str for key in item):
            digest.update(b"{")
            for index, key in enumerate(sorted(item)):
                if index:
                    digest.update(b",")
                digest.update(encode(key).encode())
                digest.update(b":")
                emit(item[key], remaining-1)
            digest.update(b"}")
        else:
            # Non-string keys must use the standard encoder's conversion and ordering.
            digest.update(encode(item).encode())

    emit(value, depth)
    return digest.hexdigest()


def save_large(path, data, *, ascii_only=False):
    """Same indent, encoding and terminal newline as the existing writers."""
    pending = path.with_suffix(".part")
    with pending.open("w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=ascii_only, allow_nan=False)
        stream.write("\n")
    pending.replace(path)


def publish_rows(root, rows, *, ending=None):
    """Embed the same recorded bytes in both files. The independent pass reconstructs them from memory."""
    require(rows, "Empty published collection")
    plain = ending is None
    path = root/("checks/collection.json" if plain else "captures/collection-end.json")
    pending = path.with_suffix(".part")
    indent = b"  " if plain else b"    "
    with pending.open("wb") as out:
        if not plain:
            header = json.dumps(ending, indent=2, ensure_ascii=False, allow_nan=False).encode()
            out.write(b'{\n  "ending": '+header.replace(b"\n", b"\n  ")+b',\n  "rows": ')
        out.write(b"[\n")
        for index, row in enumerate(rows):
            game = row["game"]
            require(game and Path(game).name == game, "Invalid public game")
            if index:
                out.write(b",\n")
            out.write(indent)
            with open_public_file(root, f"checks/{game}/status.json") as (stream, info):
                # Leave the closing brace and terminal newline out of the
                # indented body so no extra blank line is introduced.
                remaining = info.st_size-2
                require(remaining > 0, "Empty game report")
                while remaining:
                    chunk = stream.read(min(CHUNK, remaining))
                    require(chunk, "Truncated game report")
                    out.write(chunk.replace(b"\n", b"\n"+indent))
                    remaining -= len(chunk)
                require(stream.read() == b"}\n", "Unclosed game report")
            out.write(b"}")
        out.write(b"\n]\n" if plain else b"\n  ]\n}\n")
    pending.replace(path)


def _chunks(value, *, compact=False):
    parts, size = [], 0
    options = dict(separators=(",", ":")) if compact else dict(indent=2)
    for token in json.JSONEncoder(ensure_ascii=False, allow_nan=False, **options).iterencode(value):
        parts.append(token)
        size += len(token)
        if size >= CHUNK:
            yield "".join(parts)
            parts, size = [], 0
    if parts:
        yield "".join(parts)


def _health_reference(row, seal, report, size, digest):
    game, receipts = row["game"], row["receipts"]
    evidence = report["evidence"]
    require(game in seal["games"] and receipts["game"] == game == report["game"] == evidence["game"]
            and type(report["version"]) is int and report["version"] == seal["step_health_version"]
            and all(type(r["actions"]) is int for r in (report, evidence, receipts))
            and 0 < report["actions"] == evidence["actions"] == receipts["actions"] <= seal["budget"]
            and re.fullmatch("[0-9a-f]{64}", report["chain"])
            and re.fullmatch("[0-9a-f]{64}", receipts["last_prefix"])
            and receipts["last_prefix"] == evidence["last_prefix"], "Wrong game health attribution "+game)
    return dict(version=1, game=game, health_version=report["version"], actions=report["actions"],
                chain=report["chain"], last_prefix=receipts["last_prefix"], bytes=size, sha256=digest)


def _compact_health(report):
    """Keep the original root field separators for the bounded-memory reader."""
    require(isinstance(report, dict) and report, "Empty health report")
    for i, (key, value) in enumerate(report.items()):
        require(isinstance(key, str), "Invalid health report key")
        yield (",\n  " if i else "{\n  ") + json.dumps(key, ensure_ascii=False) + ": "
        yield from _chunks(value, compact=True)
    yield "\n}"


def save_health(path, row, seal, *, compact=False):
    """Publish the complete original once. Bind its exact bytes, including the final newline."""
    if not referenced(seal):
        save_large(path, row["health"])
        return None
    pending = path.with_suffix(".part")
    digest = sha256()
    with pending.open("wb") as stream:
        chunks = _compact_health if compact else _chunks
        for text in chunks(row["health"]):
            raw = text.encode()
            stream.write(raw)
            digest.update(raw)
        stream.write(b"\n")
        digest.update(b"\n")
        reference = _health_reference(row, seal, row["health"], stream.tell(), digest.hexdigest())
    pending.replace(path)
    return reference


def _health_members(stream):
    """Verify original bytes once. Decode each top-level field of the two-space writer separately."""
    digest, size = sha256(), 0
    report = {}
    page = bytearray()

    def number(literal):
        value = float(literal)
        require(isfinite(value), "Non-finite game health measurement")
        return value

    decoder = json.JSONDecoder(object_pairs_hook=_unique, parse_constant=number, parse_float=number)

    def merge():
        text = page.decode("utf-8")
        page.clear()
        fragment = decoder.decode(text)
        require(type(fragment) is dict and report.keys().isdisjoint(fragment), "Repeated game health field")
        report.update(fragment)

    # Raw newlines cannot occur inside JSON strings. Only the root has exactly two spaces
    # before a key. Preserve every original comma and line break in the physical digest.
    while block := stream.read(CHUNK):
        digest.update(block)
        size += len(block)
        offset = max(0, len(page)-len(HEALTH_MEMBER)+1)
        page.extend(block)
        while (end := page.find(HEALTH_MEMBER, offset)) >= 0:
            tail = page[end+1:]
            del page[end:]
            page.append(ord("}"))
            merge()
            page.append(ord("{"))
            page.extend(tail)
            offset = 0
    merge()
    return report, size, digest.hexdigest()


def read_health(root, row, seal):
    """Reopen the one permitted original and validate the full binding for this attempt."""
    game = row["game"]
    reason = "75 replaced game report "+game
    require(game and Path(game).name == game, reason)
    link = referenced(seal)
    require(("health_reference" in row) == link and ("health" in row) != link, reason)
    filename = f"checks/{game}/health.json"
    if link:
        reference = row["health_reference"]
        require(isinstance(reference, dict) and all(type(reference.get(k)) is int
                for k in ("version", "health_version", "actions", "bytes")), reason)
        with open_public_file(root, filename) as (stream, info):
            require(reference["bytes"] == info.st_size, reason)
            report, size, digest = _health_members(stream)
        require(size == reference["bytes"] and digest == reference.get("sha256") and
                reference == _health_reference(row, seal, report, size, digest), reason)
    else:
        raw, _ = read_public_file(root, filename)
        report = json.loads(raw)
        require(row["health"] == report, reason)
    return report


def verify_health_references(root, rows, seal):
    """Reopen every referenced report for consumers outside the original collection."""
    linked = referenced(seal)
    for row in rows:
        if linked:
            read_health(root, row, seal)
        else:
            require("health_reference" not in row, "Unexpected game health reference")


def _ascii(text):
    if text.isascii() and "\x7f" not in text:
        return text.encode("ascii")
    # The original native batch uses ensure_ascii=True, including for DEL
    # and surrogate pairs. Newlines between JSON tokens are not escaped.
    return ESCAPED.sub(lambda m: json.dumps(m[0])[1:-1], text).encode("ascii")


class CollectionPublication:
    """Recompute the exact ordered bytes of every embedded status from the caller's rows."""

    def __init__(self, root, seal, rows):
        self.root = Path(root).resolve(strict=True)
        self.seal, self.rows = seal, rows
        self.statuses = {}
        encoded = json.dumps(seal, indent=2, ensure_ascii=False, allow_nan=False).encode()
        collection = sha256(b"[\n")
        closing = sha256(b'{\n  "ending": ' + encoded.replace(b"\n", b"\n  ") + b',\n  "rows": [\n')
        batch = sha256()
        self.batch_size = 0

        def add(piece):
            self.batch_size += len(piece)
            batch.update(piece)

        add(b"{\n")
        for i, (game, row) in enumerate(zip(seal["games"], rows, strict=True)):
            require(game and game not in self.statuses and Path(game).name == game and game == row["game"],
                    "Out-of-order or repeated status")
            if i:
                collection.update(b",\n")
                closing.update(b",\n")
                add(b",\n")
            collection.update(b"  ")
            closing.update(b"    ")
            add(b"    "+json.dumps(game).encode()+b": ")
            status = sha256()
            for text in _chunks(row):
                raw = text.encode()
                status.update(raw)
                collection.update(raw.replace(b"\n", b"\n  "))
                closing.update(raw.replace(b"\n", b"\n    "))
                add(_ascii(text).replace(b"\n", b"\n    "))
            status.update(b"\n")
            self.statuses[game] = status.hexdigest()
            require(self.statuses[game] == read_public_file(self.root, f"checks/{game}/status.json", digest=True)[0],
                    "75 replaced game report "+game)
        require(self.statuses, "Empty published collection")
        collection.update(b"\n]\n")
        closing.update(b"\n  ]\n}\n")
        add(b"\n  }")
        self.batch_digest = batch.hexdigest()
        self.closing_digest = closing.hexdigest()
        require(collection.hexdigest() == read_public_file(self.root, "checks/collection.json", digest=True)[0],
                "75 mismatched collection order or content")

    def closing(self, directory, seal):
        require(self.root/"captures" == Path(directory).resolve(strict=True) and self.seal == seal
                and read_public_file(self.root, "captures/collection-end.json", digest=True)[0] == self.closing_digest,
                "75 open batch or changed closing seal")
        return dict(ending=seal, rows=self.rows)

    def read_batch(self):
        # The size of everything outside collection_rows is known before
        # reading. Its contents remain independently parsed and verified.
        with open_public_file(self.root, "checks/batch/summary.json") as (stream, info):
            outside = info.st_size-self.batch_size
            require(outside > len(MARKER), "Truncated native collection")
            first = stream.read(outside)
            marker = first.find(MARKER)
            require(marker >= 0, "Missing native collection")
            head = first[:marker+len(MARKER)]
            stream.seek(len(head))
            remaining = self.batch_size
            actual = sha256()
            while remaining:
                chunk = stream.read(min(CHUNK, remaining))
                require(chunk, "Incomplete native status")
                actual.update(chunk)
                remaining -= len(chunk)
            tail = stream.read()
        require(actual.hexdigest() == self.batch_digest and len(head)+len(tail) == outside and MARKER not in tail,
                "Altered embedded native status")
        report = json.loads(head+b"{}"+tail, object_pairs_hook=_unique)
        require(report["collection_rows"] == {}, "Repeated native collection")
        report["collection_rows"] = {r["game"]: r for r in self.rows}
        return report

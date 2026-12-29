"""Bounded-memory publication and verification of the four original V22 collection documents."""
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import open_public_file, read_public_file

CHUNK = 1 << 20
ESCAPED = re.compile(r"[^\x00-\x7e]+")
MARKER = b'\n  "collection_rows": '


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def streamed(seal):
    return (seal.get("scope") == "bounded_diagnostics" and "step_health_version" in seal
            and "window_storage" in seal)


def _unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Repeated native summary field")
    return result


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


def _chunks(value):
    parts, size = [], 0
    for token in json.JSONEncoder(indent=2, ensure_ascii=False, allow_nan=False).iterencode(value):
        parts.append(token)
        size += len(token)
        if size >= CHUNK:
            yield "".join(parts)
            parts, size = [], 0
    if parts:
        yield "".join(parts)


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

"""Stream, fingerprint and replay the full public window report without expanding it in RAM."""
from array import array
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import struct
import zlib
from tempfile import NamedTemporaryFile

FORMAT = "json-gzip-v1"
PLAIN = "windows.json"
ARCHIVE = PLAIN+".gz"
METADATA = "windows.seal.json"
CHUNK = 1 << 20


def require(condition, message):
    if not condition:
        raise ValueError("window report: "+message)


def report_name(seal):
    if not seal or "window_storage" not in seal:
        return PLAIN
    require(seal["window_storage"] == FORMAT, "unknown encoding")
    return ARCHIVE


def opened(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("window report: not a regular file")
    return os.fdopen(fd, "rb")


def record(path):
    with opened(path) as stream:
        return json.load(stream)


def fingerprint(stream, sink=None):
    digest = sha256()
    count = 0
    while chunk := stream.read(CHUNK):
        digest.update(chunk)
        count += len(chunk)
        if sink is not None:
            sink.write(chunk)
    require(count > 0, "empty report")
    return count, digest.hexdigest()


class RevisionPage:
    """Reopen one previously verified check when its window is actually written."""

    def __init__(self, public, command, event, digest):
        self.public, self.command, self.event, self.digest = public, command, event, digest

    def chunks(self, depth):
        from scripts.v14_public_prefix import read_public_file, restore_revision_columns
        raw = read_public_file(self.public, Path("checks")/(self.command+".json"))[0]
        require(sha256(raw).hexdigest() == self.digest, "revision check changed before export")
        check = restore_revision_columns(json.loads(raw))
        del raw
        require(check.get("event_ref") == self.event, "foreign revision event")
        # The audit checked every slot, ordinal and expanded semantic digest
        # before creating this page. All occurrences retain their original
        # order. Only the local, newly read JSON is modified.
        rows = check["revisions"]
        terms = check["revision_terms"]["terms"]
        encoded = {}
        total = 0
        for row in rows:
            for name in ("parent_meaning", "replacement_meaning"):
                side = row[name]
                slots = side["numeric"]["slots"]
                total += sum(map(len, slots))
                side["numeric"] = [_Column(ids, terms, encoded) for ids in slots]
        require(total == check["revision_terms"]["count"], "wrong revision page size")
        yield from _indented(rows, depth)


class _Column:
    def __init__(self, slots, terms, encoded):
        self.slots, self.terms, self.encoded = slots, terms, encoded

    def chunks(self, depth):
        if not self.slots:
            yield b"[]"
            return
        # Each syntax item has the same indentation at every occurrence
        # in this column. Bound temporary expansion independently of its length.
        prefix = b"\n" + b" " * (depth + 2)
        if depth not in self.encoded:
            self.encoded[depth] = [json.dumps(t, ensure_ascii=False, indent=2, allow_nan=False).encode().replace(
                b"\n", prefix) for t in self.terms]
        vocabulary = self.encoded[depth]
        yield b"[" + prefix
        separator = b"," + prefix
        for start in range(0, len(self.slots), 512):
            part = self.slots[start:start+512]
            require(all(type(i) is int and 1 <= i <= len(vocabulary) for i in part), "bad revision page ordinal")
            block = separator.join(vocabulary[i-1] for i in part)
            if start:
                block = separator + block
            if len(block) >= 65536:
                # A key is meaningful only within this exact depth-specific
                # vocabulary. Every occurrence is still read and hashed.
                block = _TermBlock(block)
                block.vocabulary = vocabulary
                block.key = (bool(start), array("Q", part).tobytes())
            yield block
        yield b"\n" + b" " * depth + b"]"


class _TermBlock(bytes):
    """A full JSON fragment plus its private, ordered spelling in this page."""


def write_gzip(stream, source, *, cache_bytes=96 << 20):
    """Write one ordinary gzip member with independent, reusable deflate spans.

    Z_FULL_FLUSH ends a sequence at a byte boundary and resets its history.
    A span can therefore be inserted after any other flushed span. Only the
    final ordinary compressor emits BFINAL. CRC, length and the caller's SHA
    cover *every* byte in the original order, including duplicate columns.
    """
    stream.write(struct.pack("<BBBBIBB", 31, 139, 8, 0, 0, 0, 255))
    ordinary = zlib.compressobj(3, wbits=-15)
    terms = zlib.compressobj(8, wbits=-15)
    vocabulary = None
    blocks = {}
    dirty = False
    size = crc = used = 0
    for block in source:
        size += len(block)
        crc = zlib.crc32(block, crc)
        if not isinstance(block, _TermBlock):
            stream.write(ordinary.compress(block))
            dirty = True
            continue
        if dirty:
            stream.write(ordinary.flush(zlib.Z_FULL_FLUSH))
            dirty = False
        if block.vocabulary is not vocabulary:
            blocks.clear()
            used = 0
            vocabulary = block.vocabulary
        compressed = blocks.get(block.key)
        if compressed is None:
            compressed = terms.compress(block) + terms.flush(zlib.Z_FULL_FLUSH)
            # Bound deflated payloads, compact exact slot keys and table entries.
            charge = len(compressed) + 512 + len(block.key[1])
            if used + charge <= cache_bytes:
                blocks[block.key] = compressed
                used += charge
        stream.write(compressed)
    stream.write(ordinary.flush())
    stream.write(struct.pack("<II", crc, size & 0xffffffff))


def _indented(value, base):
    """Preserve normal JSON escaping, key order and whitespace, including nested pages."""
    pending = []

    def page(obj):
        if not isinstance(obj, (RevisionPage, _Column)):
            raise TypeError(f"Unexpected window field: {type(obj).__name__}")
        pending.append(obj)
        return None

    encoder = json.JSONEncoder(ensure_ascii=False, indent=2, default=page)
    depth = base
    buffer = []
    for token in encoder.iterencode(value):
        # Only default() can request a splice. A literal null, a string
        # or a user-supplied dictionary cannot act as a placeholder.
        if pending:
            require(len(pending) == 1 and token == "null", "unexpected JSON encoder boundary")
            if buffer:
                yield "".join(buffer).encode()
                buffer.clear()
            yield from pending.pop().chunks(depth)
            continue
        if "\n" in token:
            tail = token.rsplit("\n", 1)[1]
            depth = base + len(tail) - len(tail.lstrip(" "))
            if base:
                token = token.replace("\n", "\n" + " " * base)
        buffer.append(token)
        if len(buffer) >= 8192:
            yield "".join(buffer).encode()
            buffer.clear()
    require(not pending, "truncated JSON page")
    if buffer:
        yield "".join(buffer).encode()


def archive_chunks(report):
    yield from _indented(report, 0)
    yield b"\n"


def publish(path, chunks, writer):
    """Use the ordinary atomic diagnostic writer. Observe the exact input byte stream once."""
    require(path.name == ARCHIVE, "wrong archive name")
    identity = dict(format=FORMAT, file=ARCHIVE)

    def measured():
        digest = sha256()
        count = 0
        for chunk in chunks:
            digest.update(chunk)
            count += len(chunk)
            yield chunk
        require(count > 0, "empty JSON stream")
        identity.update(json_bytes=count, json_sha256=digest.hexdigest())

    writer(path, measured())
    with opened(path) as stream:
        identity["bytes"], identity["sha256"] = fingerprint(stream)
    writer(path.with_name(METADATA), [(json.dumps(identity, sort_keys=True)+"\n").encode("ascii")])
    return identity


def verify(folder, seal, row=None, *, sink=None):
    """Bind the original command, archived bytes, gzip trailer and decoded bytes."""
    name = report_name(seal)
    command = record(folder/"windows.command.json")
    argv = command["argv"]
    extra = ["--seal-windows"] if name == ARCHIVE else []
    require(type(command["returncode"]) is int and command["returncode"] == 0
            and len(argv) == 10+len(extra) and argv[1:7] == ["-B", "-u", "-m", "scripts.v14_public_validation",
                                                            "windows", "--public"]
            and argv[8:-1] == [*extra, "--output"] and Path(argv[-1]).name == name, "changed output command")
    if row and "capture" in row:
        capture = Path(row["capture"])
        attempt = row["original"]["selected"]
        public = capture/row["game"]/("transport-retry" if attempt == "transport-retry" else "")/"public"
        require(attempt in ("initial", "transport-retry") and argv[7] == str(public)
                and Path(argv[-1]).parent.name == row["game"], "different selected attempt")
    other = folder/(ARCHIVE if name == PLAIN else PLAIN)
    require(not other.exists() and not other.is_symlink(), "ambiguous report files")
    if name == PLAIN:
        require("window_archive" not in (row or {}) and not (folder/METADATA).exists(), "changed storage contract")
        # Legacy collections only published plain JSON and no content digest.
        with opened(folder/name) as stream:
            if sink is not None:
                fingerprint(stream, sink)
            else:
                require(os.fstat(stream.fileno()).st_size > 0, "empty legacy report")
        return None
    identity = record(folder/METADATA)
    require(set(identity) == {"format", "file", "bytes", "sha256", "json_bytes", "json_sha256"}
            and identity["file"] == name and identity["format"] == FORMAT
            and type(identity["bytes"]) is type(identity["json_bytes"]) is int
            and (row is None or row.get("window_archive") == identity), "changed archive seal")
    with opened(folder/name) as stream:
        require(fingerprint(stream) == (identity["bytes"], identity["sha256"]), "changed archive bytes")
        stream.seek(0)
        with gzip.GzipFile(fileobj=stream, mode="rb") as decoded:
            require(fingerprint(decoded, sink) == (identity["json_bytes"], identity["json_sha256"]),
                    "changed JSON bytes")
    return identity


def summary(rows):
    items = {row["game"]: row["window_archive"] for row in rows}
    require(items and len(items) == len(rows), "missing or duplicated window reports")
    payload = json.dumps(items, sort_keys=True, separators=(",", ":")).encode()
    return dict(format=FORMAT, files=len(items), sha256=sha256(payload).hexdigest(),
                bytes=sum(row["bytes"] for row in items.values()), json_bytes=sum(row["json_bytes"] for row in items.values()))


def restore(folder, seal, row, output):
    """Publish only a complete verified replay. Existing files are never replaced."""
    require(output.parent.resolve() != folder.resolve() or output.name not in (PLAIN, ARCHIVE, METADATA),
            "keep the original evidence unambiguous")
    with NamedTemporaryFile(mode="wb", dir=output.parent, prefix=".windows-") as stream:
        identity = verify(folder, seal, row, sink=stream)
        stream.flush()
        os.link(stream.name, output)
    return identity


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="One game under checks/")
    parser.add_argument("--output", type=Path, help="Restore the original JSON bytes to a fresh file")
    args = parser.parse_args()
    folder = args.directory.resolve(strict=True)
    row = record(folder/"status.json")
    require(folder.name == row["game"] and row["status"] == "audited", "unverified capture")
    profile = folder.parents[1]/"profiles"/folder.name/"launch.json"
    seal = record(profile if profile.exists() else folder.parent/"manifest.json")
    result = (restore(folder, seal, row, args.output) if args.output else verify(folder, seal, row))
    print(json.dumps(result or {"file": PLAIN, "legacy": True, "sealed": False}, sort_keys=True))


if __name__ == "__main__":
    main()

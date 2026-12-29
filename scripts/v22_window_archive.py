"""Stream, fingerprint and replay the full public window report without expanding it in RAM."""
from array import array
from base64 import b64decode, b64encode
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import struct
import zlib
from tempfile import NamedTemporaryFile

LEGACY_FORMAT = "json-gzip-v1"
FORMAT = "json-gzip-v2"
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
    require(seal["window_storage"] in (LEGACY_FORMAT, FORMAT), "unknown encoding")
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

    def chunks(self, depth, *, pack=False):
        from scripts.v14_public_prefix import read_public_file
        raw = read_public_file(self.public, Path("checks")/(self.command+".json"))[0]
        require(sha256(raw).hexdigest() == self.digest, "revision check changed before export")
        check = json.loads(raw)
        del raw
        require(check.get("event_ref") == self.event, "foreign revision event")
        if pack and check["revision_terms"].get("format") == "mechanism-numeric-terms/v2":
            # Self-contained. The archive never needs a solver pathname, a
            # second file, or the original checking process to decode a page.
            page = dict(revision_terms=check["revision_terms"], revisions=check["revisions"])
            block = _PageBlock(_encoded_page(page))
            block.depth = depth
            del check, page
            yield block
            return
        yield from _revision_chunks(check, depth)


def _revision_chunks(check, depth, *, packed=False):
    if __package__:
        from scripts.v14_public_prefix import restore_revision_columns
    else:  # python scripts/v22_window_archive.py ...
        from v14_public_prefix import restore_revision_columns

    # All occurrences retain their original order. Only the local, newly
    # read JSON is modified. The source check was verified before export.
    check = restore_revision_columns(check)
    rows = check["revisions"]
    terms = check["revision_terms"]["terms"]
    encoded = {}
    conditions = {}
    total = 0
    for row in rows:
        for name in ("parent_meaning", "replacement_meaning"):
            side = row[name]
            if packed:
                # v2 restored the original immutable source array at every
                # occurrence. Re-emit its exact bytes once per nesting depth.
                source = side["conditions"]
                item = conditions.get(id(source))
                if item is None:
                    item = conditions[id(source)] = _ConditionList(source)
                side["conditions"] = item
            slots = side["numeric"]["slots"]
            total += sum(map(len, slots))
            side["numeric"] = [_Column(ids, terms, encoded, packed=packed) for ids in slots]
    require(total == check["revision_terms"]["count"], "wrong revision page size")
    yield from _indented(rows, depth)


_CANDIDATE_FORMAT = "effect-question-candidates/v1"
_COLUMN_REF = "window_effect_column"


def _map_candidates(rows, rewrite):
    if __package__:
        from scripts.v14_public_prefix import map_effect_question_lists
    else:
        from v14_public_prefix import map_effect_question_lists
    record = dict(task_arbitration=dict(candidates=rows))
    return map_effect_question_lists(record, rewrite)["task_arbitration"]["candidates"]


class _DigestColumn:
    """An ordered sequence of literal 32-byte ids. No sorting or set conversion."""

    def __init__(self, raw):
        self.raw = raw

    def values(self):
        return [self.raw[i:i + 32].hex() for i in range(0, len(self.raw), 32)]

    def chunks(self, depth):
        prefix = b"\n" + b" " * (depth + 2)
        separator = b'",' + prefix + b'"'
        yield b"[" + prefix + b'"'
        for start in range(0, len(self.raw), 32*1024):
            # Hexadecimal ids cannot contain a colon. Split in the bytes
            # encoder every 32 bytes, keeping duplicate ids and their order.
            data = self.raw[start:start+32*1024].hex(":", 32).encode("ascii")
            if start:
                yield separator
            yield data.replace(b":", separator)
        yield b'"\n' + b" " * depth + b"]"


def _expand_candidates(rows, columns, *, stream):
    seen = set()

    def expand(value):
        if not isinstance(value, dict) or _COLUMN_REF not in value:
            return value
        index = value[_COLUMN_REF]
        require(len(value) == 1 and type(index) is int and 0 <= index < len(columns)
                and index <= len(seen), "invalid candidate column reference")
        seen.add(index)
        return columns[index] if stream else columns[index].values()

    result = _map_candidates(rows, expand)
    require(len(seen) == len(columns), "unused candidate column")
    return result


class _CandidatePage:
    """Released only after every original offer has been audited."""

    def __init__(self, rows, columns, source):
        self.rows, self.columns, self.source = rows, columns, source

    def _checked(self):
        if self.source is None:
            return self.columns
        from scripts.v14_public_prefix import public_blob, read_public_file
        public, command, digest = self.source
        actual, _ = read_public_file(public, Path("decisions") / (command + ".json"), digest=True)
        require(actual == digest, "candidate decision changed before export")
        return [_DigestColumn(public_blob(public, c)) if isinstance(c, str) else c for c in self.columns]

    def __len__(self):
        return len(self.rows)

    def __iter__(self):
        return iter(_expand_candidates(self.rows, self._checked(), stream=False))

    def chunks(self, depth, *, pack=False):
        columns = self._checked()
        if not pack:
            yield from _indented(_expand_candidates(self.rows, columns, stream=True), depth)
            return
        page = dict(format=_CANDIDATE_FORMAT, columns=[b64encode(c.raw).decode("ascii") for c in columns],
                    candidates=self.rows)
        block = _PageBlock(_encoded_page(page))
        block.depth = depth
        yield block


def candidate_page(offers, *, source=None):
    """Intern complete id arrays, leaving choice, readiness and offer order intact."""
    if not isinstance(offers, list) or not offers:
        return offers
    indices = {}
    columns = []
    collision = False

    def rewrite(value):
        nonlocal collision
        if isinstance(value, dict) and _COLUMN_REF in value:
            collision = True  # A literal application value must stay a literal.
            return value
        if (not isinstance(value, list) or len(value) < 64
                or not all(isinstance(v, str) and len(v) == 64 for v in value)):
            return value
        text = "".join(value)
        try:
            raw = bytes.fromhex(text)
        except ValueError:
            return value
        if raw.hex() != text:
            return value
        if raw not in indices:
            indices[raw] = len(columns)
            digest = sha256(raw).hexdigest()
            # Existing content-addressed arrays need no second resident
            # copy across the whole run. Reauthenticate them before use.
            stored = source is not None and (source[0] / "blobs" / digest).is_file()
            columns.append(digest if stored else _DigestColumn(raw))
        return {_COLUMN_REF: indices[raw]}

    rows = _map_candidates(offers, rewrite)
    return offers if collision or not columns else _CandidatePage(rows, columns, source)


def _candidate_chunks(page, depth):
    require(list(page) == ["format", "columns", "candidates"] and isinstance(page["columns"], list)
            and page["columns"] and isinstance(page["candidates"], list)
            and all(isinstance(row, dict) for row in page["candidates"]), "invalid candidate page")
    columns = []
    seen = set()
    for text in page["columns"]:
        require(isinstance(text, str), "invalid candidate column")
        raw = b64decode(text, validate=True)
        require(len(raw) >= 32*64 and len(raw) % 32 == 0 and b64encode(raw).decode("ascii") == text
                and raw not in seen, "invalid or repeated candidate column")
        seen.add(raw)
        columns.append(_DigestColumn(raw))
    yield from _indented(_expand_candidates(page["candidates"], columns, stream=True), depth)


class _PageBlock(bytes):
    """A page whose byte boundaries come only from the JSON encoder."""


def _encoded_page(page):
    return json.dumps(page, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _page_chunks(raw, depth):
    page = json.loads(raw)
    if isinstance(page, dict) and page.get("format") == _CANDIDATE_FORMAT:
        require(raw == _encoded_page(page), "changed candidate page encoding")
        yield from _candidate_chunks(page, depth)
        return
    require(isinstance(page, dict) and list(page) == ["revision_terms", "revisions"]
            and isinstance(page["revision_terms"], dict)
            and page["revision_terms"].get("format") == "mechanism-numeric-terms/v2"
            and isinstance(page["revisions"], list) and raw == _encoded_page(page),
            "changed revision page encoding")
    # Reconstruct the same JSON that the direct, unpaged writer emits. This
    # includes every original condition, proof, refutation and repeated term.
    yield from _revision_chunks(page, depth, packed=True)


class _ConditionList:
    def __init__(self, source):
        self.source = source
        self.encoded = {}

    def chunks(self, depth):
        if depth not in self.encoded:
            raw = json.dumps(self.source, ensure_ascii=False, indent=2, allow_nan=False).encode()
            self.encoded[depth] = raw.replace(b"\n", b"\n" + b" " * depth)
        yield self.encoded[depth]


class _Column:
    def __init__(self, slots, terms, encoded, *, packed=False):
        self.packed = packed
        self.slots, self.terms, self.encoded = slots, terms, encoded

    def chunks(self, depth):
        if not self.slots:
            yield b"[]"
            return
        # Each syntax item has the same indentation at every occurrence
        # in this column. Bound temporary expansion independently of its length.
        prefix = b"\n" + b" " * (depth + 2)
        if depth not in self.encoded:
            # Keep the same one-based indexing as the source column.
            table = [None]
            table.extend(json.dumps(t, ensure_ascii=False, indent=2, allow_nan=False).encode().replace(
                b"\n", prefix) for t in self.terms)
            self.encoded[depth] = table
        vocabulary = self.encoded[depth]
        yield b"[" + prefix
        separator = b"," + prefix
        for start in range(0, len(self.slots), 512):
            part = self.slots[start:start+512]
            require(all(type(i) is int and 1 <= i < len(vocabulary) for i in part), "bad revision page ordinal")
            block = separator.join(map(vocabulary.__getitem__, part))
            if start:
                if self.packed:
                    # Verification has no deflate span boundary. Keep the
                    # separator out of the potentially large joined buffer.
                    yield separator
                else:
                    block = separator + block
            if not self.packed and len(block) >= 65536:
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


def _indented(value, base, *, pack=False):
    """Preserve normal JSON escaping, key order and whitespace, including nested pages."""
    pending = []

    def page(obj):
        if not isinstance(obj, (RevisionPage, _Column, _ConditionList, _CandidatePage, _DigestColumn)):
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
            obj = pending.pop()
            if isinstance(obj, (RevisionPage, _CandidatePage)):
                yield from obj.chunks(depth, pack=pack)
            else:
                yield from obj.chunks(depth)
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


def archive_chunks(report, *, pack=False):
    yield from _indented(report, 0, pack=pack)
    yield b"\n"


def publish(path, chunks, writer):
    """Seal the exact original JSON and its lossless, independently replayable transport."""
    require(path.name == ARCHIVE, "wrong archive name")
    identity = dict(format=FORMAT, file=ARCHIVE, pages=[])

    def measured():
        digest = sha256()
        count = offset = 0
        for chunk in chunks:
            if isinstance(chunk, _PageBlock):
                identity["pages"].append([offset, len(chunk), chunk.depth])
                for part in _page_chunks(chunk, chunk.depth):
                    digest.update(part)
                    count += len(part)
            else:
                digest.update(chunk)
                count += len(chunk)
            offset += len(chunk)
            yield chunk
        require(count > 0, "empty JSON stream")
        identity.update(json_bytes=count, json_sha256=digest.hexdigest())

    writer(path, measured())
    with opened(path) as stream:
        identity["bytes"], identity["sha256"] = fingerprint(stream)
    writer(path.with_name(METADATA), [(json.dumps(identity, sort_keys=True)+"\n").encode("ascii")])
    return identity


def _read_pages(decoded, pages):
    # Offsets, lengths and indentation are bound by the signed archive
    # identity. No magic string, user-supplied dict or path selects a page.
    at = 0
    for entry in pages:
        require(isinstance(entry, list) and len(entry) == 3 and all(type(x) is int for x in entry),
                "invalid revision page index")
        start, size, depth = entry
        require(start >= at and size > 0 and 0 <= depth <= start and depth % 2 == 0,
                "invalid revision page boundary")
        while at < start:
            part = decoded.read(min(CHUNK, start-at))
            require(part, "short ordinary window segment")
            at += len(part)
            yield part
        # Read in bounded pieces. A forged size must not make read() reserve
        # an arbitrary buffer, or allow a short final page through.
        raw = bytearray()
        while len(raw) < size:
            part = decoded.read(min(CHUNK, size-len(raw)))
            require(part, "short revision page")
            raw.extend(part)
        yield from _page_chunks(raw, depth)
        del raw
        at += size
    while part := decoded.read(CHUNK):
        yield part


def _verified_content(decoded, identity, sink):
    if identity["format"] == LEGACY_FORMAT:
        return fingerprint(decoded, sink)
    digest = sha256()
    count = 0
    for block in _read_pages(decoded, identity["pages"]):
        count += len(block)
        require(count <= identity["json_bytes"], "excess window output")
        digest.update(block)
        if sink is not None:
            sink.write(block)
    require(count > 0, "empty decoded report")
    return count, digest.hexdigest()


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
    fields = {"format", "file", "bytes", "sha256", "json_bytes", "json_sha256"}
    if seal["window_storage"] == FORMAT:
        fields.add("pages")
        require(isinstance(identity.get("pages"), list), "missing page index")
    require(set(identity) == fields
            and identity["file"] == name and identity["format"] == seal["window_storage"]
            and type(identity["bytes"]) is type(identity["json_bytes"]) is int
            and (row is None or row.get("window_archive") == identity), "changed archive seal")
    with opened(folder/name) as stream:
        require(fingerprint(stream) == (identity["bytes"], identity["sha256"]), "changed archive bytes")
        stream.seek(0)
        with gzip.GzipFile(fileobj=stream, mode="rb") as decoded:
            require(_verified_content(decoded, identity, sink) == (identity["json_bytes"], identity["json_sha256"]),
                    "changed JSON bytes")
    return identity


def summary(rows):
    items = {row["game"]: row["window_archive"] for row in rows}
    require(items and len(items) == len(rows), "missing or duplicated window reports")
    payload = json.dumps(items, sort_keys=True, separators=(",", ":")).encode()
    version = next(iter(items.values()))["format"]
    require(version in (LEGACY_FORMAT, FORMAT) and all(x["format"] == version for x in items.values()),
            "mixed window storage versions")
    return dict(format=version, files=len(items), sha256=sha256(payload).hexdigest(),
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

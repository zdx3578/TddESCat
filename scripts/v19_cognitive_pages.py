"""Independent decoding of authenticated cognitive pages and sparse replacements."""
from hashlib import sha256
import json
import zlib

CODEC = "cognitive-pages-v1"
LIMIT = 1_048_576


def require(ok, message):
    if not ok:
        raise ValueError(message)


def chunk(blob, ref, raw):
    piece = blob(ref)
    if not raw:
        decoder = zlib.decompressobj()
        piece = decoder.decompress(piece, LIMIT + 1)
        require(decoder.eof and not decoder.unused_data, "Incomplete or oversized cognitive chunk")
    require(len(piece) <= LIMIT, "Oversized cognitive chunk")
    return piece


def decoded_page(descriptor, blob, blocks=None):
    """Cache compressed spans only within the reader of one committed graph."""
    if isinstance(descriptor, str):
        return json.loads(blob(descriptor))
    codec, parts = descriptor["codec"], descriptor["chunks"]
    raw = descriptor.get("raw_chunks", [])
    require(codec in ("gear-v2", "zlib-gear-v1", CODEC) and (not raw or codec != "zlib-gear-v1") and
            isinstance(parts, list) and isinstance(raw, list) and
            all(type(i) is int and 1 <= i <= len(parts) for i in raw) and len(set(raw)) == len(raw),
            "Invalid cognitive chunk directory")
    size = descriptor["bytes"]
    if codec == CODEC:
        start, count = descriptor["offset"], descriptor["rows"]
        require(len(parts) == 1 and type(start) is type(size) is type(count) is int and
                start >= 0 and 0 < size <= LIMIT and 0 < count <= 1024, "Invalid cognitive page span")
        key = parts[0], bool(raw)
        if blocks is None:
            blocks = {}
        if key not in blocks:
            blocks[key] = chunk(blob, *key)
        data = blocks[key][start:start + size]
    else:
        plain = set(raw)
        data = b"".join(chunk(blob, ref, i in plain) for i, ref in enumerate(parts, 1))
    require(len(data) == size and sha256(data).hexdigest() == descriptor["sha256"],
            "Cognitive dispatch page changed")
    rows = json.loads(data)
    if codec != CODEC:
        return rows
    require(isinstance(rows, list), "Invalid cognitive payload")
    if "base" not in descriptor:
        require(len(rows) == count, "Incomplete cognitive page")
        return rows
    base = descriptor["base"]
    require(isinstance(base, dict) and base["codec"] == CODEC and "base" not in base and
            len(rows) == 3 and rows[0] == base["sha256"] and base["rows"] == count,
            "Cognitive replacements have lost their original base")
    _, slots, values = rows
    require(isinstance(slots, list) and isinstance(values, list) and 0 < len(slots) == len(values) <= count and
            all(type(i) is int and 1 <= i <= count for i in slots) and slots == sorted(set(slots)),
            "Invalid cognitive replacement positions")
    full = decoded_page(base, blob, blocks)
    for i, row in zip(slots, values, strict=True):
        full[i - 1] = row
    return full

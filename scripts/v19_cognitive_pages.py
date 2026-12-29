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


def restore_page_columns(rows):
    """Resolve physical columns only after checking the original span digest."""
    require(isinstance(rows, list), "Invalid cognitive page payload")
    sources = {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, list) or not row:
            continue
        if row[0] == "integer_columns_v1":
            require(len(row) == 4 and type(row[1]) is int and 0 < row[1] < 2**63 and isinstance(row[3], list),
                    "Invalid integer page columns")
            _, type_id, names, values = row
            if type(names) is int:
                require(names in sources and sources[names][0] == type_id, "Invalid integer page name source")
                names = sources[names][1]
            else:
                require(isinstance(names, list) and all(type(k) is str for k in names)
                        and len(names) == len(set(names)), "Invalid integer page names")
                sources[index] = type_id, names
            require(len(names) == len(values) and all(type(v) is int and -2**63 <= v < 2**63 for v in values),
                    "Invalid integer page values")
            rows[index - 1] = ["dict", type_id, [[k, v] for k, v in zip(names, values, strict=True)]]
        elif row[0] == "scalar_work_slots_v1":
            require(len(row) == 2 and isinstance(row[1], list), "Invalid scalar work slots")
            queue = []
            for pair in row[1]:
                require(isinstance(pair, list) and len(pair) == 2 and all(
                    type(slot) is int and 0 < slot < 2**63 for slot in pair), "Invalid scalar work pair")
                queue.append([["ref", pair[0]], ["ref", pair[1]]])
            rows[index - 1] = ["scalar_work", queue]
    return rows


def verified_payload(descriptor, blob, blocks=None):
    """Authenticate a span before interpreting either the checkpoint or document grammar."""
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
    return json.loads(data)


def decoded_document(descriptor, blob):
    """Policy inputs are whole graphs. Page columns and sparse replacements do not apply."""
    require(isinstance(descriptor, dict) and descriptor.get("codec") in ("gear-v2", "zlib-gear-v1")
            and "base" not in descriptor, "Invalid unpaged document descriptor")
    document = verified_payload(descriptor, blob)
    require(isinstance(document, dict), "Invalid unpaged document")
    return document


def decoded_page(descriptor, blob, blocks=None):
    """Cache compressed spans only within the reader of one committed graph."""
    if isinstance(descriptor, str):
        return restore_page_columns(json.loads(blob(descriptor)))
    rows = verified_payload(descriptor, blob, blocks)
    if descriptor["codec"] != CODEC:
        return restore_page_columns(rows)
    count = descriptor["rows"]
    require(isinstance(rows, list), "Invalid cognitive payload")
    if "base" not in descriptor:
        require(len(rows) == count, "Incomplete cognitive page")
        return restore_page_columns(rows)
    base = descriptor["base"]
    require(isinstance(base, dict) and base["codec"] == CODEC and "base" not in base and
            len(rows) == 3 and rows[0] == base["sha256"] and base["rows"] == count,
            "Cognitive replacements have lost their original base")
    _, slots, values = rows
    require(isinstance(slots, list) and isinstance(values, list) and 0 < len(slots) == len(values) <= count and
            all(type(i) is int and 1 <= i <= count for i in slots) and slots == sorted(set(slots)),
            "Invalid cognitive replacement positions")
    restore_page_columns(values)
    full = decoded_page(base, blob, blocks)
    for i, row in zip(slots, values, strict=True):
        full[i - 1] = row
    return full

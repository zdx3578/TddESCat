"""Independent decoding of authenticated cognitive pages and sparse replacements."""
from hashlib import sha256
import json
import re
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


def verified_bytes(descriptor, blob, blocks=None):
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
    return data


def verified_payload(descriptor, blob, blocks=None):
    return json.loads(verified_bytes(descriptor, blob, blocks))


def decoded_construction_release(release, blob):
    """Expand a committed cursor owner without mutating the physical manifest."""
    pending = release.get("pending", {})
    if "open_construction" not in pending:
        return release
    construction = pending["open_construction"]
    marker = construction["cursors"]
    if isinstance(marker, list):
        return release
    require(isinstance(marker, dict) and set(marker) == {"format", "source", "count"} and
            marker["format"] == "construction-cursors/v1" and
            type(marker["count"]) is int and marker["count"] > 0, "Invalid construction cursor directory")
    source = marker["source"]
    require(isinstance(source, dict) and source.get("codec") in ("gear-v2", "zlib-gear-v1"),
            "Unknown construction cursor codec")
    fields = {"codec", "bytes", "sha256", "chunks"}
    if source["codec"] == "gear-v2":
        fields.add("raw_chunks")
        raw = source.get("raw_chunks")
        require(isinstance(raw, list) and raw and all(type(i) is int for i in raw) and raw == sorted(set(raw)),
                "Invalid raw construction cursor chunks")
    require(set(source) == fields and type(source["bytes"]) is int and source["bytes"] > 0 and
            isinstance(source["chunks"], list) and source["chunks"], "Invalid construction cursor owner")
    rows = verified_payload(source, blob)
    require(isinstance(rows, list) and len(rows) == marker["count"] and
            all(isinstance(row, dict) and "id" in row and "execution" in row for row in rows),
            "Changed construction cursor rows")
    return dict(release, pending=dict(pending, open_construction=dict(construction, cursors=rows)))


def decoded_document(descriptor, blob):
    """Policy inputs are whole graphs. Page columns and sparse replacements do not apply."""
    require(isinstance(descriptor, dict) and descriptor.get("codec") in ("gear-v2", "zlib-gear-v1")
            and "base" not in descriptor, "Invalid unpaged document descriptor")
    document = verified_payload(descriptor, blob)
    require(isinstance(document, dict), "Invalid unpaged document")
    return document


# All fast-path alternatives describe complete, shallow JSON arrays.
# A positive decimal has at most 19 digits; strings omit escapes, control
# characters and non-ASCII. Use the normal decoder for every other form.
_POSITIVE = r"[1-9][0-9]{0,18}+"
_REFERENCE = rf'\["ref",{_POSITIVE}\]'
_ASCII = r'"[\x20-\x21\x23-\x5b\x5d-\x7e]*+"'


def _repeated(item):
    return rf"\[{item}(?:,{item})*+\]"


# The legacy row stores one reference vector. In a factored row the first
# three vectors describe programs, guards and suffixes, followed by index
# triples, answers and an optional private answer table. Syntax only: the
# dispatch reader still checks every referenced column and ordinal on use.
_REFS = _repeated(_REFERENCE)
_ORDINALS = _repeated(rf"\[{_POSITIVE},{_POSITIVE},{_POSITIVE}\]")
_ANSWERS = _repeated(rf"(?:{_POSITIVE}|{_REFERENCE})")
_CLAIMS = rf'\["scalar_claims",{_REFS}(?:,{_REFS},{_REFS},{_ORDINALS},{_ANSWERS}(?:,{_REFS})?)?\]'

# A slot encoded with at most 18 decimal digits is below 2**63.
# Larger, escaped or noncompact rows still use the checked decoder.
_SLOT = r"[1-9][0-9]{0,17}+"
_WORK_SLOTS = r'\["scalar_work_slots_v1",' + _repeated(rf"\[{_SLOT},{_SLOT}\]") + r'\]'

_PACKED = re.compile(
    _WORK_SLOTS + r'|' +
    _CLAIMS + r'|'
    r'\["scalar_work",' + _repeated(rf"\[{_REFERENCE},{_REFERENCE}\]") + r'\]|'
    rf'\["dict",{_POSITIVE},' + _repeated(rf"\[{_ASCII},{_REFERENCE}\]") + r'\]'
)


class IndexedPage:
    """Validate whole pages, retaining only physical columns and requested rows."""

    def __init__(self, data):
        text = self.text = data.decode(json.detect_encoding(data), "surrogatepass")
        self.positions = []
        self.values = []
        scan = json.JSONDecoder().raw_decode
        skip = json.decoder.WHITESPACE.match
        i = skip(text).end()
        require(text[i:i+1] == "[", "Invalid cognitive payload")
        i = skip(text, i+1).end()
        if text[i:i+1] != "]":
            while True:
                start = i
                if match := _PACKED.match(text, i):
                    i = match.end()
                    row = None
                else:
                    row, i = scan(text, i)
                    if isinstance(row, list) and row and row[0] in ("integer_columns_v1", "scalar_work_slots_v1"):
                        start = None
                    else:
                        row = None
                self.positions.append(start)
                self.values.append(row)
                i = skip(text, i).end()
                if text[i:i+1] != ",":
                    break
                i = skip(text, i+1).end()
        require(text[i:i+1] == "]" and skip(text, i+1).end() == len(text), "Trailing cognitive content")
        restore_page_columns(self.values)

    def __len__(self):
        return len(self.positions)

    def __getitem__(self, index):
        pos = self.positions[index]
        if pos is not None:
            row = json.JSONDecoder().raw_decode(self.text, pos)[0]
            if isinstance(row, list) and row and row[0] == "scalar_work_slots_v1":
                row = restore_page_columns([row])[0]
            self[index] = row
        return self.values[index]

    def __setitem__(self, index, row):
        # None is a valid replacement and must not fall back to the old row.
        self.positions[index] = None
        self.values[index] = row


def decoded_page(descriptor, blob, blocks=None, *, indexed=False):
    """Cache compressed spans only within the reader of one committed graph."""
    if isinstance(descriptor, str):
        return restore_page_columns(json.loads(blob(descriptor)))
    data = verified_bytes(descriptor, blob, blocks)
    if indexed and (descriptor["codec"] != CODEC or "base" not in descriptor):
        result = IndexedPage(data)
        if descriptor["codec"] == CODEC:
            require(len(result) == descriptor["rows"], "Incomplete cognitive page")
        return result
    rows = json.loads(data)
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
    full = decoded_page(base, blob, blocks, indexed=indexed)
    for i, row in zip(slots, values, strict=True):
        full[i - 1] = row
    return full

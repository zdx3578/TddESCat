"""Freeze the first confirmed public actions with exactly their causal dependencies."""

from collections import OrderedDict, defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
from pathlib import Path
import re
import os
import resource
import runpy
import stat
import subprocess
import sys
import tempfile
import time
import shutil
import zlib


@contextmanager
def open_public_file(public, name):
    relative = Path(name)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValueError("Invalid public evidence path")
    directory = os.open(public, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for segment in relative.parts[:-1]:
            child = os.open(segment, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd,"rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Public evidence must be a regular file")
            yield stream, info
    finally:
        os.close(directory)


def read_public_file(public, name, *, digest=False):
    with open_public_file(public, name) as (stream, info):
        contents = hashlib.file_digest(stream, "sha256").hexdigest() if digest else stream.read()
        return contents, info


def checked_payment_index(public, session, paid_commands):
    """A finished run has exactly one published seal per paid action, none for RESET."""
    version = session.get("paid_check_version", 0)
    root = public / "learning/paid-checks"
    found = {p.name for p in root.iterdir() if p.suffix in (".json", ".pending")} if root.is_dir() else set()
    if (type(version) is not int or version not in (0, 1) or root.is_symlink()
            or found != {command + ".json" for command in paid_commands} or (found and not version)):
        raise ValueError("Incomplete or unsolicited receipt payments")


def checked_payment_seal(public, session, decision, event, decision_digest, check_digest):
    """Bind the bytes published before the first source checkpoint to the original dispatch."""
    protocol = session.get("paid_check_version", 0)
    dispatched = decision.get("paid_check_version", 0)
    if (type(protocol) is not int or protocol not in (0, 1) or type(dispatched) is not int
            or dispatched != protocol):
        raise ValueError("Changed receipt payment protocol")
    if not protocol:
        return
    command = event["command_ref"]
    root = Path("learning/paid-checks")
    if (not re.fullmatch(r"c[0-9]+", command) or command != decision["command_id"]
            or decision_digest != event["dispatch"]["decision_sha256"]
            or not event["action"]["id"] or session.get("source_capability_version") != 1
            or (public / root / (command + ".pending")).exists()):
        raise ValueError("Ambiguous receipt payment or changed decision")
    expected = dict(version=1, command=command, event=event["event_id"], before=event["before_ref"],
                    response=event["response_blob"], decision=decision_digest, check=check_digest)
    seal = json.loads(read_public_file(public, root / (command + ".json"))[0])
    if not isinstance(seal, dict) or type(seal.get("version")) is not int or seal != expected:
        raise ValueError("Paid check or public ancestry changed")


def public_library_head(public):
    """Read the library from the same committed snapshot as its scientific consumers."""
    from scripts.v19_cognitive_pages import decoded_construction_release

    public=Path(public)
    session=public/"learning/session.json"
    if session.is_file() and json.loads(read_public_file(public,Path("learning/session.json"))[0]).get("knowledge_release_version")==1:
        pointer=Path("learning/cognitive-current.json")
        if not (public/pointer).is_file():
            return {}
        current=json.loads(read_public_file(public,pointer)[0])
        manifest=json.loads(public_blob(public,current["manifest"]))
        release=decoded_construction_release(manifest["knowledge_release"], lambda ref: public_blob(public,ref))
        if not isinstance(release["generation"],int) or release["generation"]<0 or not isinstance(release["pending"],dict):
            raise ValueError("Knowledge release has no matching dependency generation or pending consumers")
        return release["library"]
    old=Path("publication/current.json")
    return json.loads(read_public_file(public,old)[0]) if (public/old).is_file() else {}


def public_blob(public, digest):
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid public content identifier")
    data, _ = read_public_file(public, Path("blobs") / digest)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Public blob changed")
    return data


EFFECT_DECLARATIONS_CODEC = "public-effect-declarations/zlib-json-v1"
DECLARATION_COLUMN_CODEC = "public-effect-declarations/zlib-columns-v1"
EFFECT_CLAIM_VIEW = "public-effect-claim-view/v1"
EFFECT_QUESTION_LIST_CODEC = "public-effect-question-lists/sha256-v1"
EFFECT_CLAIM_FIELDS = (
    "holds", "value", "channel", "guard", "semantics", "context", "definition_version",
    "semantic_digest", "qualification", "port", "before_ref", "window", "phase", "numeric_scope",
    "expression", "definition_reads",
)
OPTIONAL_EFFECT_CLAIM_FIELDS = (
    "open_owner", "output_reads", "qualification_origin", "parent_predictions", "joint_prediction", "residual_omissions",
    "output_count_reads",
)


def effect_declarations_storage(record):
    if "effect_declarations_storage" not in record:
        return None
    storage = record["effect_declarations_storage"]

    def positive_integer(value):
        return type(value) is int and value > 0

    if ("effect_declarations" in record or not isinstance(storage, dict)
            or storage.get("codec") not in (EFFECT_DECLARATIONS_CODEC, DECLARATION_COLUMN_CODEC)
            or not positive_integer(storage.get("count"))):
        raise ValueError("Invalid effect declaration storage")
    chunks = storage.get("chunks")
    if (not isinstance(chunks, list) or not chunks
            or any(not isinstance(row, dict) or not positive_integer(row.get("count"))
                   or not positive_integer(row.get("bytes")) or not isinstance(row.get("sha256"), str)
                   or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"]) for row in chunks)
            or sum(row["count"] for row in chunks) != storage["count"]):
        raise ValueError("Invalid effect declaration chunk inventory")
    indexed = [c for c in chunks if "layout" in c]
    if ((storage["codec"] == DECLARATION_COLUMN_CODEC) != bool(indexed)
            or any(c["layout"] != "columns-v1" or not 1 < c["count"] <= 2048 for c in indexed)):
        raise ValueError("Inconsistent effect declaration layout")
    return storage


VERDICT_INPUTS = ("definition", "channel", "context", "qualification", "query_ref", "definition_version", "semantic_digest")
VERDICT_OUTPUTS = {"actual", "raw_value", "raw_effect", "observable", "observation_reason", "applicability",
                   "agreement", "status", "independent", "joint_status", "phase", "window", "event"}


def _copy_json_tree(value):
    # Decoded JSON has no object aliases, custom constructors or cycles.
    if type(value) is list:
        return [_copy_json_tree(x) for x in value]
    if type(value) is dict:
        return {k: _copy_json_tree(v) for k, v in value.items()}
    return value


class VerifiedRevisionHeader(dict):
    """Both meaning digests were verified. No editable meaning tree is attached."""


_reviewed_checks = ContextVar("reviewed_checks", default=None)


class _ReviewedChecks:
    """Bounded, immutable projections inside one independent verification pass."""

    limit = 32 * 1024 * 1024

    def __init__(self, public):
        self.public = public
        self.pages = OrderedDict()
        self.size = 0

    def restore(self, key):
        packed = self.pages.get(key)
        if packed is None:
            return None
        self.pages.move_to_end(key)
        check = json.loads(zlib.decompress(packed))
        check["revisions"] = [VerifiedRevisionHeader(row) for row in check["revisions"]]
        return check

    def remember(self, key, original_size, result):
        # Any refutation requires its two independently editable trees. Let
        # the ordinary reader rebuild the whole receipt in that case.
        if not all(type(row) is VerifiedRevisionHeader for row in result["revisions"]):
            return
        try:
            data = json.dumps(result, separators=(",", ":"), allow_nan=False).encode("ascii")
        except (ValueError, RecursionError):
            return
        if len(data) >= original_size:
            return
        packed = zlib.compress(data, 1)
        if len(packed) > self.limit:
            return
        while self.size + len(packed) > self.limit:
            self.size -= len(self.pages.popitem(last=False)[1])
        self.pages[key] = packed
        self.size += len(packed)


@contextmanager
def review_revision_headers(public):
    """Reopen each original. Reuse only a fully checked identical byte sequence in this pass."""
    token = _reviewed_checks.set(_ReviewedChecks(public))
    try:
        yield
    finally:
        _reviewed_checks.reset(token)


def _ordered_meaning_digest(meaning, columns, encoded, canonical, *, conditions=None):
    # Stream the exact canonical JSON of one meaning. Validate ordinals and
    # first-use ordering before this pass. Bound the temporary join size.
    proof = hashlib.sha256(b"{")
    for i, name in enumerate(sorted(meaning)):
        if i:
            proof.update(b",")
        proof.update(canonical(name))
        proof.update(b":")
        if name == "conditions" and conditions is not None:
            proof.update(conditions)
            continue
        if name != "numeric":
            proof.update(canonical(meaning[name]))
            continue
        proof.update(b"[")
        for j, column in enumerate(columns):
            if j:
                proof.update(b",")
            proof.update(b"[")
            for start in range(0, len(column), 512):
                if start:
                    proof.update(b",")
                proof.update(b",".join(encoded[k - 1] for k in column[start:start + 512]))
            proof.update(b"]")
        proof.update(b"]")
    proof.update(b"}")
    return proof.hexdigest()


def _revision_slots(words, limit, remaining):
    if not isinstance(words, list):
        raise ValueError("Expected revision runs")
    slots = []
    continued = False
    for word in words:
        if type(word) is not int:
            raise ValueError("Invalid revision run")
        if word > 0:
            if word > limit or (slots and slots[-1]+1 == word) or len(slots) >= remaining:
                raise ValueError("Invalid revision slot")
            slots.append(word)
            continued = False
        else:
            if not slots or continued or word == 0 or slots[-1]-word > limit or len(slots)-word > remaining:
                raise ValueError("Invalid revision run length")
            slots.extend(range(slots[-1]+1, slots[-1]-word+1))
            continued = True
    return slots


def _revision_ordinal(index, used, limit):
    if type(index) is not int or not 1 <= index <= min(used+1, limit):
        raise ValueError("Invalid revision column reference")
    return max(used, index)


def restore_revision_columns(check):
    """Read v2 as a v1 view. No semantic validation is skipped on the expanded view."""
    table = check.get("revision_terms")
    if not isinstance(table, dict) or table.get("format") != "mechanism-numeric-terms/v2":
        return check
    if (set(table) != {"format", "count", "terms", "columns", "conditions"}
            or type(table["count"]) is not int or table["count"] < 8 * 2048
            or not isinstance(table["terms"], list) or not 0 < 2 * len(table["terms"]) <= table["count"]
            or not isinstance(table["columns"], list) or not isinstance(table["conditions"], list)):
        raise ValueError("Invalid revision column table")

    remaining = table["count"]
    columns = []
    seen = set()
    for words in table["columns"]:
        slots = _revision_slots(words, len(table["terms"]), remaining)
        # Runs have exactly one canonical coding, so test the shorter sequences.
        key = tuple(words)
        if key in seen:
            raise ValueError("Duplicate revision column")
        seen.add(key)
        remaining -= len(slots)
        columns.append(slots)
    conditions = table["conditions"]
    if (any(not isinstance(c, list) for c in conditions)
            or len({json.dumps(c, allow_nan=False) for c in conditions}) != len(conditions)):
        raise ValueError("Invalid or duplicate revision conditions")

    remaining = table["count"]
    used_columns = used_conditions = 0
    rows = []
    for row in check["revisions"]:
        output = dict(row)
        for name in ("parent_meaning", "replacement_meaning"):
            meaning = row[name]
            index = meaning.get("conditions")
            used_conditions = _revision_ordinal(index, used_conditions, len(conditions))
            ref = meaning.get("numeric")
            if not isinstance(ref, dict) or set(ref) != {"columns"} or not isinstance(ref["columns"], list):
                raise ValueError("Missing revision column references")
            slots = []
            for k in ref["columns"]:
                used_columns = _revision_ordinal(k, used_columns, len(columns))
                remaining -= len(columns[k-1])
                if remaining < 0:
                    raise ValueError("Excess revision occurrences")
                slots.append(columns[k-1])
            # The read-only window writer can share both. Independent editable
            # trees are detached below when a full meaning is actually retained.
            output[name] = dict(meaning, numeric=dict(slots=slots), conditions=conditions[index-1])
        rows.append(output)
    if remaining or used_columns != len(columns) or used_conditions != len(conditions):
        raise ValueError("Missing or unused revision columns")
    catalog = dict(format="mechanism-numeric-terms/v1", count=table["count"], terms=table["terms"])
    return dict(check, revisions=rows, revision_terms=catalog)


def expand_revision_terms(check, *, revision_headers=False):
    """Validate every term and occurrence. Full readers also get independent editable trees.

    Lineage-only consumers can omit the two verified meanings on rows with no
    refuted query. Any actual refutation still carries both complete meanings.
    """
    if "revision_terms" not in check:
        for row in check.get("revisions", ()):
            for field in ("parent_meaning", "replacement_meaning"):
                meaning = row.get(field)
                if isinstance(meaning, dict) and isinstance(meaning.get("numeric"), dict):
                    raise ValueError("Missing numeric revision catalog")
        return check

    def canonical(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

    source = restore_revision_columns(check)
    table = source["revision_terms"]
    if (not isinstance(table, dict) or set(table) != {"format", "count", "terms"}
            or table["format"] != "mechanism-numeric-terms/v1" or type(table["count"]) is not int
            or table["count"] <= 2048 or not isinstance(table["terms"], list)
            or not 0 < 2 * len(table["terms"]) <= table["count"]):
        raise ValueError("Invalid numeric revision catalog")
    terms = table["terms"]
    if any(not isinstance(t, dict) or set(t) != {"code", "ports", "guard"} for t in terms):
        raise ValueError("Invalid or duplicate numeric revision term")
    encoded = list(map(canonical, terms))
    if len(set(encoded)) != len(terms):
        raise ValueError("Invalid or duplicate numeric revision term")
    used = total = 0
    revisions = []
    # A v2 column has exactly one immutable ordinal in this validated
    # receipt. No witness or result is shared between distinct receipts.
    packed = source is not check
    seen_columns, conditions, meanings = set(), {}, {}
    for index, row in enumerate(source["revisions"]):
        omit = revision_headers and not row.get("refuted_queries")
        restored = VerifiedRevisionHeader(row) if omit else dict(row)
        for side in ("parent", "replacement"):
            field = side + "_meaning"
            meaning = row[field]
            ref = meaning["numeric"]
            if not isinstance(ref, dict) or set(ref) != {"slots"} or not isinstance(ref["slots"], list):
                raise ValueError("Missing numeric revision slots")
            columns = ref["slots"]
            if packed:
                original = check["revisions"][index][field]
            for position, slots in enumerate(columns):
                if not isinstance(slots, list):
                    raise ValueError("Expected an ordered revision column")
                total += len(slots)
                if packed:
                    ordinal = original["numeric"]["columns"][position]
                    # First-use bounds only grow. A repeated reference has
                    # already passed the stricter bounds at its first use.
                    if ordinal in seen_columns:
                        continue
                    seen_columns.add(ordinal)
                for slot in slots:
                    if type(slot) is not int or not 1 <= slot <= len(terms) or slot > used + 1:
                        raise ValueError("Invalid numeric revision ordinal")
                    if slot > used:
                        used = slot
            if omit and packed:
                # Include every field of the compressed meaning, including
                # ordered columns and conditions. The digest is still over
                # the complete original JSON, and compared on every side.
                key = canonical(original)
                if key not in meanings:
                    number = original["conditions"]
                    if number not in conditions:
                        conditions[number] = canonical(meaning["conditions"])
                    meanings[key] = _ordered_meaning_digest(
                        meaning, columns, encoded, canonical, conditions=conditions[number])
                digest = meanings[key]
                del restored[field]
            elif omit:
                digest = _ordered_meaning_digest(meaning, columns, encoded, canonical)
                del restored[field]
            else:
                numeric = [[_copy_json_tree(terms[k - 1]) for k in slots] for slots in columns]
                restored[field] = dict(meaning, numeric=numeric)
                if source is not check:
                    restored[field]["conditions"] = _copy_json_tree(meaning["conditions"])
                digest = hashlib.sha256(canonical(restored[field])).hexdigest()
            if digest != row[side + "_semantics"]:
                raise ValueError("Numeric revision meaning changed")
        revisions.append(restored)
    if used != len(terms) or total != table["count"]:
        raise ValueError("Unreferenced or missing numeric revision term")
    result = dict(check, revisions=revisions)
    del result["revision_terms"]
    return result


def expand_effect_verdicts(check, declarations, decision_sha256, *, revision_headers=False):
    """Recover each ordered verdict only from its own sealed dispatch."""
    table = check.get("effect_query_checks")
    if not isinstance(table, dict):
        return expand_revision_terms(check, revision_headers=revision_headers)
    if (set(table) != {"format", "decision_sha256", "count", "query_sha256", "output_sha256", "templates", "slots"}
            or table["format"] not in ("sealed-effect-verdicts/v1", "sealed-effect-verdicts/v2")
            or type(table["count"]) is not int
            or not isinstance(decision_sha256, str) or not re.fullmatch("[0-9a-f]{64}", decision_sha256)
            or table["decision_sha256"] != decision_sha256 or not isinstance(table["slots"], list)
            or not isinstance(table["templates"], list) or not table["count"] == len(table["slots"]) > 2048
            or 2 * len(table["templates"]) > table["count"]
            or check["coverage"]["queries"] != dict(format="sealed-effect-coverage/v1",
                                                   decision_sha256=decision_sha256, count=table["count"])):
        raise ValueError("Invalid sealed verdict metadata")
    templates = table["templates"]
    has_prior = False
    for template in templates:
        if not isinstance(template, dict):
            raise ValueError("Invalid verdict template")
        fields = VERDICT_OUTPUTS
        if "prior_evidence" in template:
            has_prior = True
            fields = VERDICT_OUTPUTS | {"prior_evidence"}
            prior = template["prior_evidence"]
            if prior is not None and (not isinstance(prior, dict) or prior.keys() != {"status", "event"}
                                      or not all(isinstance(value, str) for value in prior.values())):
                raise ValueError("Invalid prior verdict evidence")
            if "typed_observation" in template:
                fields = fields | {"typed_observation"}
                reading = template["typed_observation"]
                if (not isinstance(reading, dict)
                        or reading.keys() != {"interface", "operand", "value", "model", "port", "query", "status"}
                        or not isinstance(reading["query"], str) or reading["status"] != template.get("status")
                        or type(reading["value"]) is not type(template.get("actual"))
                        or reading["value"] != template.get("actual")):
                    raise ValueError("Invalid typed verdict observation")
        if template.keys() != fields or template["event"] != check["event_ref"]:
            raise ValueError("Changed verdict columns or receipt event")
    if has_prior != (table["format"] == "sealed-effect-verdicts/v2"):
        raise ValueError("Wrong prior verdict format")
    from tests.bench.v14_computation_process import digest

    if digest(dict(templates=templates, slots=table["slots"])) != table["output_sha256"]:
        raise ValueError("Changed sealed verdict assignment")
    order = hashlib.sha256()
    seen, used, restored = set(), 0, []
    for q, slot in zip(declarations, table["slots"], strict=True):
        if type(slot) is not int or not 1 <= slot <= min(used + 1, len(templates)):
            raise ValueError("Unknown or out-of-order verdict template")
        used = max(used, slot)
        ref = q["query_ref"]
        if ref in seen or not re.fullmatch("[0-9a-f]{64}", ref):
            raise ValueError("Invalid verdict identity")
        seen.add(ref)
        order.update(ref.encode("ascii"))
        row = {k: q[k] for k in VERDICT_INPUTS}
        row.update(templates[slot - 1])
        if "typed_observation" in row and row["typed_observation"]["query"] != ref:
            raise ValueError("Typed observation belongs to another query")
        for key in ("actual", "raw_value", "prior_evidence", "typed_observation"):
            if isinstance(row.get(key), (dict, list)):
                row[key] = _copy_json_tree(row[key])
        restored.append(row)
    if used != len(templates) or order.hexdigest() != table["query_sha256"]:
        raise ValueError("Changed order or unused verdict templates")
    return dict(expand_revision_terms(check, revision_headers=revision_headers), effect_query_checks=restored)


def read_public_check(public, filename, *, raw=None, revision_headers=False):
    if raw is None:
        raw, _ = read_public_file(public, Path("checks") / filename)
    review = _reviewed_checks.get() if revision_headers and type(raw) is bytes else None
    key = None
    if review is not None and public == review.public:
        key = str(filename), hashlib.sha256(raw).digest()
        restored = review.restore(key)
        if restored is not None:
            return restored
    check = json.loads(raw)
    if not isinstance(check.get("effect_query_checks"), dict):
        result = expand_revision_terms(check, revision_headers=revision_headers)
        if key is not None and "revision_terms" in check:
            review.remember(key, len(raw), result)
        return result
    # Verdict templates also depend on a separate decision and its source
    # blobs. Reopen those dependencies and reconstruct the verdicts every time.
    encoded, _ = read_public_file(public, Path("decisions") / filename)
    digest = hashlib.sha256(encoded).hexdigest()
    decision = json.loads(encoded)
    if decision["command_id"] + ".json" != filename:
        raise ValueError("Wrong decision for stored verdicts")
    return expand_effect_verdicts(check, effect_declaration_rows(public, decision, verdict_only=True), digest,
                                  revision_headers=revision_headers)


def coverage_triples(declarations, check, decision_sha256=None):
    """Stream each original coverage row from the sealed dispatch and ordered verdicts."""
    units = check["coverage"]["queries"]
    results = check["effect_query_checks"]
    if isinstance(units, list):
        yield from zip(declarations, results, units, strict=True)
        return
    if (not isinstance(units, dict) or type(units.get("count")) is not int or not results
            or not isinstance(decision_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", decision_sha256)
            or units != dict(format="sealed-effect-coverage/v1", count=len(results), decision_sha256=decision_sha256)):
        raise ValueError("Invalid coverage reference or decision identity")
    seen = set()
    for q, outcome in zip(declarations, results, strict=True):
        common = {key: q[key] for key in ("definition", "query_ref", "definition_version", "channel", "context")}
        if q["query_ref"] in seen or any(outcome[k] != value for k, value in common.items()):
            raise ValueError("Changed or repeated ordered coverage verdict")
        seen.add(q["query_ref"])
        yield q, outcome, dict(common, guard=q["predicate"], semantics=q["semantics"], role=q["operand"],
                               pre_action_references=q["reads"], expected=q["value"], asserted=q["holds"],
                               verdict=outcome["status"])


def decode_declaration_columns(data, count, *, verdict_only=False):
    """Validate all columns. Settlement needs just the original verdict inputs."""
    if (not isinstance(data, dict) or set(data) != {"fields", "columns"}
            or not isinstance(data["fields"], list) or not isinstance(data["columns"], list)
            or not all(isinstance(k, str) for k in data["fields"])
            or not len(data["fields"]) == len(set(data["fields"])) == len(data["columns"])
            or not {"query_ref", "definition", "qualification"}.issubset(data["fields"])
            or type(count) is not int or not 1 < count <= 2048):
        raise ValueError("Invalid declaration schema")
    rows = [{} for _ in range(count)]
    for key, column in zip(data["fields"], data["columns"]):
        if not isinstance(column, dict) or not isinstance(column.get("values"), list):
            raise ValueError("Missing declaration values")
        kind, values = column.get("kind"), column["values"]
        needed = not verdict_only or key in VERDICT_INPUTS
        if kind == "literal" and len(column) == 2 and len(values) == count:
            if needed:
                for row, item in zip(rows, values):
                    row[key] = item
        elif kind == "constant" and len(column) == 2 and len(values) == 1:
            if needed:
                for row in rows:
                    row[key] = _copy_json_tree(values[0])
        elif (kind == "indexed" and len(column) == 3 and 2 <= len(values) <= count // 2
              and isinstance(column.get("slots"), list) and len(column["slots"]) == count):
            used = 0
            for row, slot in zip(rows, column["slots"]):
                if type(slot) is not int or not 1 <= slot <= min(used + 1, len(values)):
                    raise ValueError("Invalid declaration slot")
                used = max(used, slot)
                if needed:
                    row[key] = _copy_json_tree(values[slot - 1])
            if used != len(values):
                raise ValueError("Unreferenced declaration value")
        else:
            raise ValueError("Invalid declaration column")
    return rows


def effect_declaration_rows(public, record, *, verdict_only=False):
    storage = effect_declarations_storage(record)
    if storage is None:
        yield from record.get("effect_declarations", ())
        return
    for chunk in storage["chunks"]:
        decoder = zlib.decompressobj()
        try:
            raw = decoder.decompress(public_blob(public, chunk["sha256"]), chunk["bytes"] + 1)
        except zlib.error as error:
            raise ValueError("Invalid effect declaration compression") from error
        if len(raw) != chunk["bytes"] or not decoder.eof or decoder.unused_data:
            raise ValueError("Effect declaration chunk size mismatch")
        rows = json.loads(raw)
        if "layout" in chunk:
            rows = decode_declaration_columns(rows, chunk["count"], verdict_only=verdict_only)
        if not isinstance(rows, list) or len(rows) != chunk["count"] or any(not isinstance(r, dict) for r in rows):
            raise ValueError("Effect declaration chunk contents mismatch")
        yield from rows


def map_effect_question_lists(record, rewrite):
    def fields(row, names):
        if row and row.get("source") == "endpoint" and row.get("reason") == "test_endpoint_transform":
            subject = row.get("subject")
            if not isinstance(subject, list) or len(subject) != 5:
                raise ValueError("Invalid endpoint subject")
            ids = rewrite(subject[2])
            if ids is subject[2]:
                return row
            return dict(row, subject=[*subject[:2], ids, *subject[3:]])
        if not row or row.get("reason") != "distinguish_effect_definitions":
            return row
        return dict(row, **{name: rewrite(row[name]) for name in names if name in row})

    def candidate(row):
        revised = fields(row, ("subject",))
        if revised is not row:
            domain = revised.get("comparison_domain")
            if isinstance(domain, dict) and "target" in domain:
                revised["comparison_domain"] = dict(domain, target=rewrite(domain["target"]))
        return revised

    result = dict(record)
    arbitration = record.get("task_arbitration")
    if arbitration is not None:
        saved = dict(arbitration)
        for name in ("choice", "baseline"):
            if name in saved:
                saved[name] = candidate(saved[name])
        if "candidates" in saved:
            saved["candidates"] = [candidate(row) for row in saved["candidates"]]
        result["task_arbitration"] = saved
    if "question_contracts" in record:
        result["question_contracts"] = [fields(row, ("subject", "queries")) for row in record["question_contracts"]]
    return result


def effect_question_list_entries(record):
    if "effect_question_storage" not in record:
        return {}
    storage = record["effect_question_storage"]
    if not isinstance(storage, dict) or len(storage) != 2 or storage.get("codec") != EFFECT_QUESTION_LIST_CODEC:
        raise ValueError("Invalid effect question storage")
    entries = storage.get("entries")
    if not isinstance(entries, dict) or not entries or any(
        not re.fullmatch(r"[a-f0-9]{64}", ref) or type(count) is not int or count <= 0
        for ref, count in entries.items()
    ):
        raise ValueError("Invalid effect question storage inventory")
    return entries


def resolve_effect_question_lists(record, read):
    entries = effect_question_list_entries(record)
    seen = set()

    def rewrite(value):
        if not isinstance(value, dict) or "effect_question_list" not in value:
            return value
        digest = value["effect_question_list"]
        if len(value) != 1 or not isinstance(digest, str) or digest not in entries:
            raise ValueError("Invalid effect question list reference")
        seen.add(digest)
        return read(value, digest, entries[digest])

    expanded = map_effect_question_lists(record, rewrite)
    if seen != entries.keys():
        raise ValueError("Incomplete effect question list inventory")
    return expanded


QUERY_BRANCH_CODEC = "public-query-branches/zlib-hex-v1"


def _branch_bytes(key, data):
    if (not isinstance(data, dict) or data.keys() != {"bytes", "payload"}
            or type(data["bytes"]) is not int or type(data["payload"]) is not str
            or not 0 < len(data["payload"]) < data["bytes"] or len(data["payload"]) % 2
            or not re.fullmatch(r"[0-9a-f]+", data["payload"])):
        raise ValueError("Invalid query branch encoding")
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(bytes.fromhex(data["payload"]), data["bytes"] + 1)
    except (zlib.error, OverflowError) as exc:
        raise ValueError("Invalid compressed query branches") from exc
    if (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail
            or len(raw) != data["bytes"] or hashlib.sha256(raw).hexdigest() != key):
        raise ValueError("Changed query branches")
    return raw


QUERY_FIELD_CODEC = "public-query-fields/json-v1"


class _QueryFields:
    """Resolve only the actual ordered occurrences in this signed dispatch."""

    def __init__(self, record):
        self.entries = []
        if "query_field_storage" in record:
            storage = record["query_field_storage"]
            if (not isinstance(storage, dict) or storage.keys() != {"codec", "entries"}
                    or storage["codec"] != QUERY_FIELD_CODEC or not isinstance(storage["entries"], list)
                    or not storage["entries"]):
                raise ValueError("Invalid query field storage")
            self.entries = storage["entries"]
        self.position = 0
        self.seen = [0]*len(self.entries)

    def restore(self, row, field):
        value = row.get(field)
        if value is None:
            return row
        self.position += 1
        if not isinstance(value, dict) or "query_field_ref" not in value:
            return row
        ref = value["query_field_ref"]
        if len(value) != 1 or type(ref) is not int or not 1 <= ref <= len(self.entries):
            raise ValueError("Invalid query field reference")
        entry = self.entries[ref-1]
        offset = self.seen[ref-1]
        if not offset and (not isinstance(entry, dict) or entry.keys() != {"field", "positions", "body", "digest"}
                           or not isinstance(entry["positions"], list) or len(entry["positions"]) < 2
                           or type(entry["body"]) is not str
                           or hashlib.sha256(entry["body"].encode()).hexdigest() != entry["digest"]):
            raise ValueError("Invalid query field material")
        if (entry["field"] != field or offset >= len(entry["positions"])
                or type(entry["positions"][offset]) is not int or entry["positions"][offset] != self.position):
            raise ValueError("Misplaced query field")
        self.seen[ref-1] += 1
        item = json.loads(entry["body"])
        if (not isinstance(item, list if field == "effects" else dict)
                or isinstance(item, dict) and "query_field_ref" in item):
            raise ValueError("Invalid query field shape")
        return {**row, field: item}

    def check(self):
        for count, entry in zip(self.seen, self.entries, strict=True):
            if not count or count != len(entry["positions"]):
                raise ValueError("Unreferenced query fields")


def expand_query_branches(record):
    """Restore the semantic version of every binding without editing the signed tree."""
    fields = _QueryFields(record)
    entries = {}
    if "query_branch_storage" in record:
        storage = record["query_branch_storage"]
        if (not isinstance(storage, dict) or len(storage) != 2 or storage.get("codec") != QUERY_BRANCH_CODEC
                or not isinstance(storage.get("entries"), dict) or not storage["entries"]):
            raise ValueError("Invalid query branch inventory")
        entries = storage["entries"]
    targets = defaultdict(list)

    def effect(port):
        rows = port.get("branches", [])
        if isinstance(rows, list):
            return port
        key = rows.get("query_branch_list") if isinstance(rows, dict) and len(rows) == 1 else None
        if type(key) is not str or key not in entries:
            raise ValueError("Invalid query branch reference")
        changed = dict(port)
        targets[key].append(changed)
        return changed

    def update(row, field, transform):
        modified = None
        for i, child in enumerate(row.get(field, ())):
            value = transform(child)
            if value is not child:
                if modified is None:
                    modified = list(row[field])
                modified[i] = value
        return row if modified is None else {**row, field: modified}

    def rejection(row):
        row = fields.restore(row, "condition")
        previous = row.get("evidence")
        if not previous:
            return row
        value = update(fields.restore(previous, "effects"), "effects", effect)
        return row if value is previous else dict(row, evidence=value)

    def binding(row):
        return update(row, "rejections", rejection)

    def attempt(row):
        return update(row, "bindings", binding)

    batch = update(record.get("query_batch") or {}, "attempts", attempt)
    batch = update(batch, "readers", lambda row: fields.restore(row, "probe"))
    fields.check()
    if targets.keys() != entries.keys():
        raise ValueError("Unreferenced query branches")
    for key, calls in targets.items():
        raw = _branch_bytes(key, entries[key])
        values = json.loads(raw)
        if not isinstance(values, list) or not values:
            raise ValueError("Invalid query branches")
        calls[0]["branches"] = values
        # Reuse the JSON decoder's field-name table over bounded groups of
        # repeated calls. Each gets a distinct tree, including mutable leaves.
        width = max(1, (4 << 20) // (len(raw) + 1))
        for start in range(1, len(calls), width):
            group = calls[start:start+width]
            copies = (json.loads(b"[" + b",".join([raw]*len(group)) + b"]")
                      if len(group) > 1 else [json.loads(raw)])
            for call, rows in zip(group, copies, strict=True):
                call["branches"] = rows
    if not entries and not fields.entries:
        return record
    expanded = dict(record, query_batch=batch)
    expanded.pop("query_branch_storage", None)
    expanded.pop("query_field_storage", None)
    return expanded


def expand_effect_question_lists(public, record):
    from scripts.v22_ranking_attempts import expand_ranking_attempts
    return _expand_question_lists(public, expand_query_branches(expand_ranking_attempts(record)))


def _expand_question_lists(public, record):
    decoded = {}

    def read(_reference, digest, count):
        if digest not in decoded:
            raw = public_blob(public, digest)
            if len(raw) != 32*count:
                raise ValueError("Effect question list size mismatch")
            decoded[digest] = [raw[i:i+32].hex() for i in range(0, len(raw), 32)]
        return list(decoded[digest])

    expanded = resolve_effect_question_lists(record, read)
    expanded.pop("effect_question_storage", None)
    return expanded


def check_effect_question_list_blobs(public, record):
    verified = set()

    def check(value, digest, count):
        if digest not in verified:
            actual, info = read_public_file(public, Path("blobs") / digest, digest=True)
            if info.st_size != 32*count or actual != digest:
                raise ValueError("Frozen effect question list blob changed")
            verified.add(digest)
        return value

    resolve_effect_question_lists(record, check)


def expand_public_decision(public, record):
    record = expand_effect_question_lists(public, record)
    if "effect_declarations_storage" not in record:
        return record
    expanded = dict(record, effect_declarations=list(effect_declaration_rows(public, record)))
    del expanded["effect_declarations_storage"]
    return expanded


def decode_public_decision(public, contents):
    return expand_public_decision(public, json.loads(contents))


def public_decision_matches(public, contents, decision):
    record = json.loads(contents)
    # Readers can have restored either list family independently. Compare
    # each at the same representation without opening unrelated blobs.
    if "query_branch_storage" not in decision and "query_field_storage" not in decision:
        record = expand_query_branches(record)
    if "effect_question_storage" not in decision:
        record = _expand_question_lists(public, record)
    if "attempt_storage" not in (decision.get("scalar_work") or {}):
        from scripts.v22_ranking_attempts import expand_ranking_attempts
        record = expand_ranking_attempts(record)
    storage = effect_declarations_storage(record)
    if storage is None or "effect_declarations_storage" in decision:
        return record == decision
    rows = decision.get("effect_declarations")
    if not isinstance(rows, list) or len(rows) != storage["count"]:
        return False
    if len(record) != len(decision) or any(k not in decision or decision[k] != v for k, v in record.items()
                                           if k != "effect_declarations_storage"):
        return False
    return all(a == b for a, b in zip(effect_declaration_rows(public, record), rows, strict=True))


def read_public_decision(public, filename):
    contents, _ = read_public_file(public, Path("decisions") / filename)
    return decode_public_decision(public, contents)


def check_effect_claim_source(prediction, decision, command, decision_digest):
    view = prediction["effect_claim_view"]
    storage = effect_declarations_storage(decision)
    seal = command.get("dispatch")
    if (not isinstance(view, dict) or type(view.get("count")) is not int or storage is None
            or not isinstance(seal, dict) or seal.get("format") != "public-action-dispatch/v1"
            or view != dict(format=EFFECT_CLAIM_VIEW, decision_sha256=decision_digest, count=storage["count"])
            or seal.get("decision_sha256") != decision_digest or command.get("kind") != "action"
            or not command.get("prediction_ref") == command["command_id"] == decision["command_id"]
            or command["before_ref"] != decision["before_ref"] or decision["action"] != prediction["action"]
            or prediction["created_before_command"] != dict(command_id=command["command_id"], sequence=command["sequence"])):
        raise ValueError("Prediction effect claim view differs from its original sealed decision")
    values, scope = prediction["predicted_values"], prediction["query_scope"]
    if (not isinstance(values, dict) or not isinstance(scope, list)
            or any(not isinstance(key, str) for key in scope) or scope != sorted(set(scope))
            or any(key.startswith("claim-") for key in values)
            or values.keys() != {key for key in scope if not key.startswith("claim-")}
            or len(scope) != len(values) + storage["count"]):
        raise ValueError("Prediction effect claim scope is incomplete")


def expand_effect_claims(prediction, declarations):
    values = prediction["predicted_values"]
    expected = {key for key in prediction["query_scope"] if key.startswith("claim-")}
    for row in declarations:
        key = "claim-" + row["query_ref"]
        if key not in expected:
            raise ValueError("Prediction effect claim scope differs from its declarations")
        expected.remove(key)
        claim = {field: row[field] for field in EFFECT_CLAIM_FIELDS}
        claim["relation_reads"] = row.get("relation_reads", [])
        for field in OPTIONAL_EFFECT_CLAIM_FIELDS:
            if field in row:
                claim[field] = row[field]
                if field == "output_reads":
                    claim["output_revalidation"] = row["output_revalidation"]
        values[key] = claim
    if expected:
        raise ValueError("Prediction effect claim scope differs from its declarations")
    del prediction["effect_claim_view"]
    return prediction


def checked_prediction_decision(public, filename, raw, prediction, decision_bytes, decision):
    command = json.loads(read_public_file(public, Path("commands") / filename)[0])
    seal = command.get("dispatch") or {}
    if (command["command_id"] + ".json" != filename
            or seal.get("prediction_sha256") != hashlib.sha256(raw).hexdigest()):
        raise ValueError("Frozen prediction changed or belongs to another command")
    check_effect_claim_source(prediction, decision, command, hashlib.sha256(decision_bytes).hexdigest())


def read_public_prediction(public, filename):
    raw, _ = read_public_file(public, Path("predictions") / filename)
    prediction = json.loads(raw)
    if "effect_claim_view" not in prediction:
        return prediction
    decision_bytes, _ = read_public_file(public, Path("decisions") / filename)
    decision = json.loads(decision_bytes)
    checked_prediction_decision(public, filename, raw, prediction, decision_bytes, decision)
    return expand_effect_claims(prediction, effect_declaration_rows(public, decision))


def read_public_decision_and_prediction(public, filename, *, decision_bytes=None):
    """Read both logical records while decoding each declaration chunk once."""
    if decision_bytes is None:
        decision_bytes, _ = read_public_file(public, Path("decisions") / filename)
    return _decision_and_prediction(public, filename, decision_bytes, json.loads(decision_bytes))


def _decision_and_prediction(public, filename, decision_bytes, decision, *, forecast_sha=None):
    """Expand a private decision parse and freshly opened forecast from the same command."""
    raw, _ = read_public_file(public, Path("predictions") / filename)
    if forecast_sha is not None and hashlib.sha256(raw).hexdigest() != forecast_sha:
        raise ValueError("Frozen prediction changed on reread")
    prediction = json.loads(raw)
    from_decision = "effect_claim_view" in prediction
    if from_decision:
        checked_prediction_decision(public, filename, raw, prediction, decision_bytes, decision)
    decision = expand_public_decision(public, decision)
    if from_decision:
        prediction = expand_effect_claims(prediction, decision["effect_declarations"])
    return decision, prediction


def joint_composition_path(ref):
    if not isinstance(ref, str) or not re.fullmatch(r"[a-f0-9]{64}", ref):
        raise ValueError("Invalid typed joint certificate reference")
    return Path("publication/joint-compositions") / (ref + ".json")


def check_event_names(event):
    command = event["command_ref"]
    if not re.fullmatch(r"c[0-9]{9,}",command) or not re.fullmatch(r"e-[a-f0-9]{16}-" + command, event["event_id"]):
        raise ValueError("Invalid event or command identity")
    before = event["before_ref"]
    if before is not None and not re.fullmatch(r"e-[a-f0-9]{16}-c[0-9]{9,}",before):
        raise ValueError("Invalid public predecessor")


def ordered_event_paths(public):
    """The GUID hash in an event name can change on RESET. Only commands order the ledger."""
    paths = (public / "events").glob("*.json")
    return sorted(paths, key=lambda path: int(path.stem.rsplit("-c", 1)[-1]))


def tracks_source_semantics(public):
    path=Path("learning/session.json")
    return (public/path).is_file() and json.loads(read_public_file(public,path)[0]).get("source_semantics_version")==1


def tracks_cognitive_closure(public):
    path = Path("learning/session.json")
    if not (public / path).is_file():
        return False
    session = json.loads(read_public_file(public, path)[0])
    if "cognitive_closure_version" not in session:
        return False
    version = session["cognitive_closure_version"]
    if type(version) is not int or not 1 <= version <= 32:
        raise ValueError(f"Unsupported cognitive closure version: {version!r}")
    return True


def check_pending_order(diagnosis, original, later=None):
    used = diagnosis.get("last_consumptions", [])
    retired = {r["id"] for r in used}
    eligible = {r["id"]: r for r in original}
    if (diagnosis.get("request_order_version") != 1 or len(retired) != len(used)
            or len(eligible) != len(original)
            or any(not all(eligible.get(r["id"], {}).get(k) == r[k] for k in ("window", "owner")) for r in used)
            or not retired <= set(diagnosis["retired_requests"])
            or later is not None and later[:len(used)] != used
            or diagnosis["pending_requests"] != [r for r in original if r["id"] not in retired]):
        raise ValueError("Changed diagnosis request order or consumption")
    return used


def committed_action_verdicts(public, head, *, observations=None):
    from scripts.v19_cognitive_pages import decoded_construction_release

    verdicts = {}
    cursor = head
    path = Path("learning/session.json")
    session = json.loads(read_public_file(public, path)[0]) if (public/path).is_file() else {}
    stable = session.get("request_order_version", 0)
    carry = session.get("window_carry_version", 0)
    if type(carry) is not int or carry not in (0, 1, 2, 3) or carry and stable != 1:
        raise ValueError("Unbound construction evidence protocol")
    if type(stable) is not int or stable not in (0, 1):
        raise ValueError("Unknown diagnosis request ordering")
    prev_ref = later = None
    while cursor is not None:
        epoch = json.loads(public_blob(public,cursor))
        release = decoded_construction_release(epoch.get("knowledge_release") or {}, lambda ref: public_blob(public, ref))
        current = epoch.get("self_diagnosis")
        if stable and current is not None:
            if current["record"] != prev_ref:
                prev_ref, later = current["record"], None
                record = json.loads(public_blob(public, prev_ref))
                original = record["pending_requests"]
                basis = current.get("construction_evidence")
                waiting = current.get("construction_waiting")
                segment = record["source_sequence"] - record["end_step"] if carry == 3 else None
            if carry == 3 and (type(current.get("construction_segment")) is not int
                               or current["construction_segment"] != segment):
                raise ValueError("Changed construction segment within a diagnosis window")
            if carry >= 2 and (not isinstance(waiting, dict) or current.get("construction_waiting") != waiting):
                raise ValueError("Changed blocked construction within a diagnosis window")
            if carry and (not isinstance(basis, dict) or current.get("construction_evidence") != basis):
                raise ValueError("Changed construction evidence within a diagnosis window")
            later = check_pending_order(current, original, later)
        progress = epoch.get("cognitive_progress") or {}
        legacy = "closed" not in progress
        rows = progress.get("closed", ())
        latest = progress.get("latest") if legacy else None
        if latest and epoch["changes"]["phase"] == "settled" and latest["event"] == epoch["event"]:
            rows = (latest,)
        if observations is not None:
            phase = epoch["changes"]["phase"]
            observations["manifest_order"][cursor] = len(observations["manifest_order"])
            event = epoch["event"]
            diagnosis = epoch.get("self_diagnosis")
            if diagnosis is not None:
                observations["diagnoses"][diagnosis["record"]] = dict(
                    manifest=cursor, event=event, sequence=epoch["sequence"], parent=epoch["parent"],
                    publication_ns=diagnosis["publication_ns"], bytes=diagnosis["record_bytes"], phase=phase)
            if event is not None and progress.get("confirmed") == event:
                if phase == "event_fit":
                    observations["fits"].setdefault(event, cursor)
                observations["watermarks"].setdefault(event, dict(
                    manifest=cursor, sequence=epoch["sequence"], phase=phase,
                    cognition=dict(confirmed=event, completed=progress.get("completed"),
                                   counts=progress["counts"], open=progress["open"]),
                    knowledge={k: release[k] for k in ("library", "generation", "pending") if k in release}))
                if observations["audit_head"] is None and phase in ("settled", "dispatch"):
                    observations["audit_head"] = dict(event=event, manifest=cursor, sequence=epoch["sequence"])
        for row in rows:
            event = row["event"]
            if legacy and verdicts.get(event) == row:
                continue
            if event in verdicts or row["verdict"] not in ("L","R","F"):
                raise ValueError("An action has more than one effective final verdict")
            proof = json.loads(public_blob(public,row["proof"]))
            if (proof["event"],proof["verdict"]) != (event,row["verdict"]):
                raise ValueError("Final verdict does not belong to its original intervention")
            verdicts[event] = row
            if observations is not None:
                observations["verdicts"][event] = dict(manifest=cursor, sequence=epoch["sequence"],
                                                       event=epoch["event"], proof=row["proof"])
        cursor = epoch["parent"]
    return verdicts


def confirmed_public_response(public, event, command):
    from scripts.check_v13_process import parameter_key

    response = json.loads(public_blob(public, event["response_blob"]))
    guid = response["guid"]
    frames = response["frame"]
    shapes = [[len(frame), len(frame[0]) if frame else 0] for frame in frames]
    if (event["intervention_group"] != guid or event["event_id"].split("-")[1] != hashlib.sha256(guid.encode()).hexdigest()[:16]
            or response["game_id"] != event["version_refs"]["game"]
            or parameter_key(response["action_input"]) != parameter_key(event["action"])
            or event["action"]["id"] and guid != command["expected_guid"]
            or not frames or len(frames) != event["frame_count"] or shapes != event["frame_shapes"]
            or any(not width or any(len(row) != width for row in frame)
                   for frame, (_, width) in zip(frames, shapes, strict=True))):
        raise ValueError(f"Confirmation changed its original response or ordered frames at {event['event_id']}")
    return response


def inspect_ledger_work(public, event, work, *, committed):
    ref = event["command_ref"] + ".json"
    seal = event.get("dispatch")
    decision = (seal["decision_sha256"] if seal is not None else
                read_public_file(public, Path("decisions") / ref, digest=True)[0])
    dispatch = json.loads(public_blob(public, work["dispatch"]))
    if (dispatch["event"] != event["before_ref"] or dispatch["changes"]["phase"] != "dispatch"):
        raise ValueError(f"Ledger work lost its original pre-action dispatch at {event['event_id']}")
    if committed:
        proof = json.loads(public_blob(public, work["proof"]))
        check = read_public_file(public, Path("checks") / ref, digest=True)[0]
        if (proof["decision"] != decision or proof["check"] != check
                or proof["stage"] != "event_fit" or proof["necessary_complete"] is not True):
            raise ValueError(f"Committed verdict differs from its original frozen decision or check at {event['event_id']}")
        return dict(dispatch=work["dispatch"], decision_sha256=decision, check_sha256=check, verdict_proof=work["proof"])
    if work["decision"] != decision:
        raise ValueError(f"Unfinished ledger work differs from its frozen decision at {event['event_id']}")
    return dict(dispatch=work["dispatch"], decision_sha256=decision)


def temporal_input_protocol(first, *records):
    """Old captures omit this marker. New history evidence stays on its session's protocol."""
    key = "temporal_input_version"
    current = key in first
    for record in (first, *records):
        if (key in record) != current or current and (type(record[key]) is not int or record[key] != 2):
            raise ValueError("Unsupported or changed program and circuit history version")
    return current


def continuous_history(event, prior, response):
    """Causal suffix after this receipt. Its coverage uses the pre-dispatch suffix."""
    if (receipt_boundary(event, prior, response) != "continuous" or event["action"]["id"] == 7
            or response["state"] != "NOT_FINISHED"):
        return False
    shape = tuple(map(len, prior["frame"][-1]))
    return bool(response["frame"]) and all(tuple(map(len, frame)) == shape for frame in response["frame"])


def receipt_boundary(event, prior, response):
    if prior and prior["game_id"] != response["game_id"]:
        return "different_game"
    if prior and prior["guid"] != response["guid"]:
        return "different_session"
    if not event["action"]["id"] or response.get("full_reset") is True:
        return "reset"
    if not prior:
        return "missing_predecessor"
    if prior["levels_completed"] != response["levels_completed"]:
        return "level_boundary"
    if prior["state"] != "NOT_FINISHED":
        return "inactive_predecessor"
    return "continuous"


def indexed_transient_questions(event, prior, response):
    """Enumerate indexed residual opportunities using the public receipt alone."""
    if receipt_boundary(event, prior, response) != "continuous":
        return []
    before = prior["frame"][-1]
    frames = response["frame"]
    shape = [len(before), len(before[0])]
    expected = []
    if (len(frames) > 1 and all(len(f) == shape[0] and all(len(row) == shape[1] for row in f) for f in frames)):
        for phase, frame in enumerate(frames[:-1]):
            groups = defaultdict(list)
            for x in range(shape[1]):
                for y in range(shape[0]):
                    old, value = before[y][x], frame[y][x]
                    if old != value and value != frames[-1][y][x]:
                        groups[old, value].append([x, y])
            for (old, new), points in sorted(groups.items()):
                body = dict(game=prior["game_id"], level=prior["levels_completed"], shape=shape,
                            available=sorted(prior["available_actions"]), action=event["action"],
                            before_ref=event["before_ref"], event=event["event_id"], window="indexed",
                            phase=phase, blob=event["response_blob"], old=old, new=new, points=points)
                encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
                expected.append(dict(body, id=hashlib.sha256(encoded.encode()).hexdigest()))
    return expected


def window_public_observation(event, response, prior, *, include_residuals=False):
    before = None if prior is None else prior["frame"][-1]
    continuous = bool(event["action"]["id"] and prior is not None and prior.get("state") == "NOT_FINISHED"
                      and prior.get("levels_completed") is not None
                      and prior["levels_completed"] == response.get("levels_completed"))
    boundary = receipt_boundary(event, prior, response) if include_residuals else None
    if boundary is not None:
        continuous = boundary == "continuous"
    phases = []
    aligned = continuous
    frames = response["frame"]
    for ordinal, frame in enumerate(frames):
        aligned = aligned and (len(frame), len(frame[0])) == (len(before), len(before[0]))
        changed = None
        transient = None
        if aligned:
            changed = sum(a != b for row, current in zip(before, frame, strict=True)
                          for a, b in zip(row, current, strict=True))
            final = frames[-1]
            if (len(final), len(final[0])) == (len(before), len(before[0])):
                transient = sum(a != b and a == c for old, current, last in zip(before, frame, final, strict=True)
                                for a, b, c in zip(old, current, last, strict=True))
        phases.append(dict(phase=ordinal, shape=event["frame_shapes"][ordinal], changed=changed,
                           held=None if changed is None else len(frame)*len(frame[0])-changed,
                           returned_by_final=transient))
    fields = ("state", "levels_completed", "win_levels", "available_actions")
    result = dict(before=None if prior is None else {key: prior.get(key) for key in fields},
                  after={key: response.get(key) for key in fields}, phases=phases)
    if include_residuals:
        comparable = boundary == "continuous" and all(phase["changed"] is not None for phase in phases)
        result["indexed_residuals"] = dict(
            status="readable" if comparable else boundary if boundary != "continuous" else "unaligned",
            ids=[row["id"] for row in indexed_transient_questions(event, prior, response)] if comparable else [])
    return result


def live_cognitive_progress(public, *, verify_receipts=False, include_windows=False):
    """Join raw confirmations to the effective current cognitive verdicts."""
    from scripts.check_v13_process import check_dispatch_seal, check_receipt_command

    if include_windows and not verify_receipts:
        raise ValueError("Action windows require verified original receipts")
    marker=Path("learning/cognitive-current.json")
    if not (public/marker).is_file() or not tracks_cognitive_closure(public):
        return None
    require_seal = verify_receipts and json.loads(
        read_public_file(public, Path("learning/session.json"))[0]).get("raw_action_dispatch_version") == 1
    pointer=json.loads(read_public_file(public,marker)[0])
    manifest=json.loads(public_blob(public,pointer["manifest"]))
    progress=manifest["cognitive_progress"]
    sequence=manifest["sequence"]
    commands={}
    for path in sorted((public/"commands").glob("*.json")):
        command=json.loads(read_public_file(public,path.relative_to(public))[0])
        if command["command_id"]!=path.stem or command["sequence"]!=len(commands)+1:
            raise ValueError("Nonsequential original public command log")
        commands[path.stem]=command
    paths=sorted((public/"events").glob("*.json"),key=lambda p:int(p.stem.rsplit("-c",1)[-1]))
    confirmations=[]
    public_observations = {}
    used=set()
    previous=None
    previous_response=None
    for path in paths:
        event=json.loads(read_public_file(public,path.relative_to(public))[0])
        check_event_names(event)
        ref,cmd=event["event_id"],event["command_ref"]
        if (ref!=path.stem or cmd in used or event["before_ref"]!=(None if previous is None else previous["event_id"])
                or previous is not None and event["sequence"]<=previous["sequence"]):
            raise ValueError("Original public receipt chain repeated or changed an event")
        command=commands.get(cmd)
        if command is None:
            # A command may have been appended after the snapshot of its directory.
            return None
        if command["completion"]=="sent" and command.get("response_blob")!=event["response_blob"]:
            command=json.loads(read_public_file(public,Path("commands")/(cmd+".json"))[0])
            commands[cmd]=command
        check_receipt_command(command,event,event["version_refs"]["game"],allow_sent=True)
        if verify_receipts:
            response = confirmed_public_response(public, event, command)
            if event["action"]["id"]:
                if previous_response is None or event["action"]["id"] not in previous_response["available_actions"]:
                    raise ValueError(f"Action was outside its original preceding public domain at {ref}")
                if require_seal and event.get("dispatch") is None:
                    raise ValueError(f"Missing original frozen dispatch at {ref}")
                check_dispatch_seal(public, event, command, (previous, previous_response))
            if include_windows:
                public_observations[ref] = window_public_observation(
                    event, response, previous_response, include_residuals=True)
            previous_response = response
        confirmations.append(event)
        used.add(cmd)
        previous=event
    if (pointer!=json.loads(read_public_file(public,marker)[0]) or
            set(paths)!=set((public/"events").glob("*.json"))):
        return None
    cutoff=[e for e in confirmations if e["sequence"]<=sequence]
    tail=confirmations[len(cutoff):]
    if (not cutoff or cutoff[-1]["event_id"]!=progress["confirmed"] or len(tail)>1
            or tail and tail[0]["before_ref"]!=progress["confirmed"]):
        raise ValueError("Confirmed transport tail escaped its original cognitive predecessor")
    for cmd,command in commands.items():
        if command["kind"] in ("action","reset") and command["completion"]=="confirmed" and cmd not in used:
            raise ValueError("A confirmed command has no original public event")
    unconfirmed=[dict(command=cmd,kind=c["kind"],completion=c["completion"],before=c["before_ref"])
                 for cmd,c in commands.items() if c["kind"] in ("action","reset") and cmd not in used
                 and c["completion"] in ("prepared","sent","outcome_unknown")]
    failure=None
    if tail:
        event,=tail
        ref=event["event_id"]
        if not verify_receipts:
            confirmed_public_response(public, event, commands[event["command_ref"]])
        if event["action"]["id"]:
            if not verify_receipts:
                check_dispatch_seal(public,event,commands[event["command_ref"]])
            failure_path=Path("learning/cognitive-journal")/(ref+"-ingestion-failure.json")
            if (public/failure_path).is_file():
                failure=json.loads(read_public_file(public,failure_path)[0])
                decision=Path("decisions")/(event["command_ref"]+".json")
                if (failure["event"]!=ref or failure["before"]!=event["before_ref"]
                        or failure["response"]!=event["response_blob"] or failure["dispatch"]!=pointer["manifest"]
                        or manifest["changes"]["phase"]!="dispatch"
                        or failure["decision"]!=read_public_file(public,decision,digest=True)[0] or failure["owner"]!="ingestion"
                        or not failure["error"]):
                    raise ValueError("Ingestion failure does not identify the original frozen intervention")
    window_evidence = dict(watermarks={}, verdicts={}, fits={}, diagnoses={}, manifest_order={}, audit_head=None) if include_windows else None
    verdicts=committed_action_verdicts(public,pointer["manifest"],observations=window_evidence)
    opened=progress["open"]
    ordinary={e["event_id"] for e in cutoff if e["action"]["id"]}
    if set(verdicts) & set(opened) or not (set(verdicts) | set(opened)) <= ordinary:
        raise ValueError("Orphan or duplicate current verdict in the confirmed ordinary log")
    counts=dict.fromkeys(("N","L","R","T","F","O"),0)
    ledger=[]
    resets=[]
    previous=None
    for event in confirmations:
        ref=event["event_id"]
        if not event["action"]["id"]:
            kind="initial_reset" if previous is None else (
                "session_reset" if previous["intervention_group"]!=event["intervention_group"] else "reset")
            resets.append(dict(event=ref,command=event["command_ref"],sequence=event["sequence"],kind=kind))
            if include_windows:
                resets[-1].update(before=event["before_ref"], response=event["response_blob"],
                                  public=public_observations[ref])
            previous=event
            continue
        previous=event
        root=opened.get(ref)
        if ref in verdicts:
            status,source=verdicts[ref]["verdict"],"committed_verdict"
        elif root is not None:
            recorded_sequence = root.get("sequence", event["sequence"] if "closed" not in progress else None)
            if (root["before"],root["response"],recorded_sequence)!=(event["before_ref"],event["response_blob"],event["sequence"]):
                raise ValueError("Unfinished work belongs to a different confirmed intervention")
            seal=event.get("dispatch")
            if seal is not None and root["decision"]!=seal["decision_sha256"]:
                raise ValueError("Unfinished work changed the frozen confirmation decision")
            fault=root.get("failure")
            status="O" if fault is None else "T" if fault.get("reason")=="required_cognition_deadline" else "F"
            if root["status"]!=status or status=="T" and not (
                    fault.get("owner")=="event_fit" and 0<fault.get("limit_seconds",0)<=fault.get("elapsed_seconds",0)):
                raise ValueError("Unfinished action does not have its reported outcome or deadline")
            source="committed_open_work"
        else:
            status="F" if event["sequence"]>sequence and failure else "O"
            source="unabsorbed_confirmation" if event["sequence"]>sequence else "missing_verdict"
        counts["N"]+=1
        counts[status]+=1
        row = dict(event=ref,command=event["command_ref"],sequence=event["sequence"],
                   before=event["before_ref"],response=event["response_blob"],verdict=status,source=source)
        if verify_receipts:
            evidence = dict(action=event["action"], frame_shapes=event["frame_shapes"],
                            request_sha256=event["request_sha256"], seal=event.get("dispatch"))
            work = verdicts.get(ref, root)
            if work is not None:
                evidence.update(inspect_ledger_work(public, event, work, committed=ref in verdicts))
            if include_windows:
                evidence["public"] = public_observations[ref]
            row["evidence"] = evidence
        ledger.append(row)
    prefix_counts=counts.copy()
    for row in ledger[len(ordinary):]:
        prefix_counts["N"]-=1
        prefix_counts[row["verdict"]]-=1
    if (pointer!=json.loads(read_public_file(public,marker)[0]) or
            set(paths)!=set((public/"events").glob("*.json"))):
        return None
    verified = {} if not verify_receipts else {"receipt_verification": dict(manifest=pointer["manifest"],
        receipts=len(confirmations), sealed_dispatches=sum(r["evidence"]["seal"] is not None for r in ledger),
        final_verdicts=len(verdicts))}
    if include_windows:
        verified["window_evidence"] = window_evidence
    return {**progress,**verified,"confirmed":confirmations[-1]["event_id"],"counts":counts,"confirmed_actions":ledger,
            "confirmed_resets":resets,"unconfirmed_commands":unconfirmed,"committed_counts_match":prefix_counts==progress["counts"],
            "unregistered_receipt":tail[0]["event_id"] if tail else None,"ingestion_failure":failure}


def checked_source_epoch(public,event,raw,*,allow_open=False):
    ref=event["event_id"]
    path=Path("learning/cognitive-journal")/(ref+"-settled.json")
    phase="settled"
    if not (public/path).is_file() and tracks_cognitive_closure(public):
        phase="event_fit"
        path=path.with_name(ref+"-event_fit.json")
        if not allow_open and not (public/path.with_name(ref+"-adjudication.json")).is_file():
            raise ValueError("Confirmed receipt still has unfinished necessary work")
    pointer=json.loads(read_public_file(public,path)[0])
    manifest=json.loads(public_blob(public,pointer["manifest"]))
    scope=manifest["source_watermarks"]
    storage=scope.get("proof_storage","blobs")
    if storage=="grounding":
        verified_proof=hashlib.sha256(raw).hexdigest()==scope["proof"]
    elif storage=="blobs":
        verified_proof=public_blob(public,scope["proof"])==raw
    else:
        raise ValueError("Unsupported source proof storage")
    if (manifest["event"]!=ref or manifest["sequence"]!=event["sequence"]
            or manifest["response"]!=event["response_blob"] or manifest["changes"]["phase"]!=phase
            or scope["confirmed"]!=ref or scope["completed"]!=ref or scope["continuation"] is not None
            or not verified_proof):
        raise ValueError("Verified source epoch disagrees with its confirmed receipt")
    return path,pointer


def choose_prefix(public, budget):
    files = sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c",1)[-1]))
    source_through = None
    closure_tracked=tracks_cognitive_closure(public)
    required_through=0
    if tracks_source_semantics(public):
        path=Path("learning/cognitive-current.json")
        if not (public/path).is_file():
            return None
        current=json.loads(read_public_file(public,path)[0])
        manifest=json.loads(public_blob(public,current["manifest"]))
        source=manifest["cognitive_progress"] if closure_tracked else manifest["source_watermarks"]
        source_through=int(source["completed"].rsplit("-c",1)[-1])
    selected, ordinary = [], 0
    for path in files:
        event = json.loads(read_public_file(public, path.relative_to(public))[0])
        check_event_names(event)
        if source_through is not None and event["sequence"]>source_through:
            return None
        cmd = event["command_ref"] + ".json"
        sent = public / "commands" / cmd
        if not sent.is_file() or json.loads(read_public_file(public, sent.relative_to(public))[0]).get("completion") != "confirmed":
            return None
        if not (public / "predictions" / cmd).is_file():
            return None
        if event["action"]["id"]:
            ticket = public / "learning/cognitive-journal" / (event["before_ref"] + "-dispatch.json")
            if not all(p.is_file() for p in (public/"checks"/cmd, public/"decisions"/cmd, ticket)):
                return None
            ordinary += 1
        selected.append(event)
        if event["action"]["id"] and closure_tracked:
            adj=public/"learning/cognitive-journal"/(event["event_id"]+"-adjudication.json")
            if adj.is_file():
                latest=json.loads(public_blob(public,json.loads(read_public_file(public,adj.relative_to(public))[0])["manifest"]))
                required_through=max(required_through,latest["sequence"])
        if ordinary == budget:
            return selected if event["sequence"]>=required_through else None
        if ordinary and json.loads(public_blob(public,event["response_blob"]))["state"] == "WIN":
            return selected if event["sequence"]>=required_through else None
    return None


def prefix_identity(selected):
    rows = [(e["event_id"], e["request_sha256"], e["response_blob"]) for e in selected]
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def freeze_prefix(public, destination, selected):
    if not selected or selected[0]["action"]["id"] != 0:
        raise ValueError("The retained public prefix must start with its confirmed RESET")
    destination.mkdir(parents=True)
    known = set()
    shared_frames = set()
    def transfer(name):
        data, info = read_public_file(public,name)
        dst = destination / name
        dst.parent.mkdir(parents=True,exist_ok=True)
        dst.write_bytes(data)
        os.utime(dst,ns=(info.st_atime_ns,info.st_mtime_ns))
        return dst
    from scripts.v19_cognitive_pages import CODEC, decoded_construction_release, decoded_page
    page_keys = set()
    page_blocks = {}

    def owner_bytes(owner):
        raw_indices=set(owner.get("raw_chunks", ()))
        raw=b"".join(b if i in raw_indices else zlib.decompress(b) for i,b in enumerate(
            (public_blob(public,k) for k in owner["chunks"]),1))
        assert len(raw)==owner["bytes"] and hashlib.sha256(raw).hexdigest()==owner["sha256"]
        return raw
    library_files = set()
    joint_compositions = set()
    count_receipts = set()
    count_guards = set()

    def copy_joint_composition(ref):
        if ref not in joint_compositions:
            transfer(joint_composition_path(ref))
            joint_compositions.add(ref)

    def copy_count_operation(link, *, join=False):
        ref = link["operation"]
        while True:
            if not isinstance(ref, str) or not re.fullmatch(r"[a-f0-9]{64}", ref):
                raise ValueError("Invalid frozen count operation")
            if ref in count_receipts:
                break
            name = Path("learning/operations") / (ref + ".json")
            raw = transfer(name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != ref:
                raise ValueError("Frozen count operation changed")
            count_receipts.add(ref)
            body = json.loads(raw)["body"]
            ref = (body.get("join",{}).get("maintenance",{}).get("previous") if join else
                   body["count_update"].get("before_operation"))
            if ref is None:
                break

    def copy_library(kind, ref):
        if not isinstance(ref, str) or not re.fullmatch(r"[0-9a-f]{64}", ref):
            raise ValueError("Invalid frozen library identity")
        if (kind, ref) in library_files:
            return
        filename = ("construction-" if kind == "construction" else "") + ref + ".json"
        data = transfer(Path("publication") / filename).read_bytes()
        if hashlib.sha256(data).hexdigest() != ref:
            raise ValueError("Frozen library content differs from its manifest")
        library_files.add((kind, ref))
        record = json.loads(data)
        for row in record.get("evidence", ()):
            if "joint_evidence" in row:
                copy_joint_composition(row["joint_evidence"]["certificate"])
        for ancestor in record.get("applied_jobs", {}).values():
            copy_library("publication", ancestor)
        walk(record)

    def walk(item):
        if isinstance(item,dict):
            if "knowledge_release" in item:
                release = item["knowledge_release"]
                logical = decoded_construction_release(release, lambda ref: public_blob(public, ref))
                if logical is not release:
                    # Copy the physical owner and then walk its logical rows once.
                    walk(release["pending"]["open_construction"]["cursors"]["source"]["chunks"])
                    item = dict(item, knowledge_release=logical)
                head = logical["library"]
                for kind in ("publication", "construction"):
                    if kind in head:
                        copy_library(kind, head[kind])
            for value in item.values():
                walk(value)
            if item.get("codec") == CODEC and "chunks" in item:
                identity = json.dumps(item, sort_keys=True)
                if identity not in page_keys:
                    page_keys.add(identity)
                    # Keep at most one graph's current block and its base in flight.
                    active = {item["chunks"][0], item.get("base",item)["chunks"][0]}
                    for key in list(page_blocks):
                        if key[0] not in active:
                            del page_blocks[key]
                    walk(decoded_page(item, lambda ref: public_blob(public,ref), page_blocks))
            elif item.get("codec") in ("zlib-gear-v1","gear-v2") and "chunks" in item:
                walk(json.loads(owner_bytes(item)))
        elif isinstance(item,list):
            for value in item:
                walk(value)
        elif isinstance(item,str) and re.fullmatch("[a-f0-9]{64}",item) and item not in known:
            path = public/"blobs"/item
            if not path.is_file():
                return
            known.add(item)
            data=transfer(Path("blobs")/item).read_bytes()
            assert hashlib.sha256(data).hexdigest()==item
            if data[:1] in (b"{",b"["):
                try:
                    decoded=json.loads(data)
                except (ValueError,UnicodeDecodeError):
                    return
                walk(decoded)
    def transfer_shared_frames(event,grounding):
        response=json.loads(public_blob(public,event["response_blob"]))
        for row in grounding["frames"]:
            ref=row.get("shared_frame")
            if ref is None:
                continue
            if not re.fullmatch("[a-f0-9]{64}",ref):
                raise ValueError("Invalid shared public frame identity")
            ordinal=row["frame"]
            if type(ordinal) is not int or not 0<=ordinal<len(response["frame"]):
                raise ValueError("Shared frame escaped its recorded receipt window")
            frame=response["frame"][ordinal]
            material=bytes(value for line in frame for value in line)
            dimensions=[len(frame),len(frame[0])]
            sha=hashlib.sha256(material).hexdigest()
            expected=hashlib.sha256(json.dumps([dimensions,sha],separators=(",",":")).encode()).hexdigest()
            if row["shape"]!=dimensions or ref!=expected:
                raise ValueError("Shared frame does not identify the raw public frame")
            if ref in shared_frames:
                continue
            artifact=json.loads(transfer(Path("learning/public-frames")/(ref+".json")).read_bytes())
            if artifact["dimensions"]!=dimensions or owner_bytes(artifact["owner"])!=material:
                raise ValueError("Shared public frame content differs from its raw receipt")
            walk(artifact["owner"]["chunks"])
            shared_frames.add(ref)
    for item in ("supervision.json","native-access.json","agent.toml","arc-source.json","supervisor.lock"):
        transfer(item)
    tracked = tracks_source_semantics(public)
    count_dependencies = False
    if tracked:
        session = json.loads(transfer(Path("learning/session.json")).read_bytes())
        count_dependencies = session.get("count_dependency_version") in (1, 2)
    for n in range(1,selected[-1]["sequence"]+1):
        cmd = transfer(Path("commands")/f"c{n:09}.json")
        tx=json.loads(cmd.read_bytes())
        assert tx["sequence"]==n and tx["completion"] in ("confirmed","explicit_rejection")
        assert hashlib.sha256(tx["request_body"].encode()).hexdigest()==tx["request_sha256"]
        walk(tx.get("response_blob"))
    grouped=[]
    receipt_roots = set()
    journal_roots = set()
    for e in selected:
        check_event_names(e)
        ref=e["event_id"]
        ev=transfer(Path("events")/(ref+".json"))
        assert json.loads(ev.read_bytes())==e
        grouped.append({"event_id":ref,"event_file":"events/"+ref+".json"})
        cmd=e["command_ref"]+".json"
        transfer(Path("predictions")/cmd)
        if tracked:
            raw=transfer(Path("grounding")/(ref+".json")).read_bytes()
            transfer_shared_frames(e,json.loads(raw))
            path,pointer=checked_source_epoch(public,e,raw)
            transfer(path)
            walk(pointer)
            journal_roots.add(pointer["manifest"])
            receipt_roots.add(pointer["manifest"])
        if not e["action"]["id"]:
            continue
        adjudication=Path("learning/cognitive-journal")/(e["event_id"]+"-adjudication.json")
        if (public/adjudication).is_file():
            pointer = json.loads(transfer(adjudication).read_bytes())
            walk(pointer)
            journal_roots.add(pointer["manifest"])
            receipt_roots.add(pointer["manifest"])
        for sub in ("checks","decisions"):
            result = transfer(Path(sub)/cmd)
            if sub != "decisions":
                continue
            decision_bytes = result.read_bytes()
            record = json.loads(decision_bytes)
            if tracked and (session.get("paid_check_version") or "paid_check_version" in record):
                copied = transfer(Path("learning/paid-checks") / cmd)
                decision_digest = hashlib.sha256(decision_bytes).hexdigest()
                check_digest = read_public_file(destination, Path("checks") / cmd, digest=True)[0]
                checked_payment_seal(public, session, record, e, decision_digest, check_digest)
                if copied.read_bytes() != read_public_file(public, Path("learning/paid-checks") / cmd)[0]:
                    raise ValueError("Changed payment during prefix transfer")
            transferred_lists = set()

            def transfer_list(value, digest, count):
                if digest not in transferred_lists:
                    path = Path("blobs") / digest
                    if digest not in known:
                        transfer(path)
                    known.add(digest)
                    transferred_lists.add(digest)
                return value

            resolve_effect_question_lists(record, transfer_list)
            if transferred_lists:
                check_effect_question_list_blobs(destination, record)
            storage = effect_declarations_storage(record)
            if storage is not None:
                for chunk in storage["chunks"]:
                    digest = chunk["sha256"]
                    if digest not in known:
                        transfer(Path("blobs") / digest)
                        known.add(digest)
            for query in effect_declaration_rows(destination, record):
                expression = query.get("expression")
                joint = expression.get("joint_output") if isinstance(expression,dict) else None
                if joint:
                    copy_joint_composition(joint["certificate"])
                for link in (query.get("joint_prediction") or {}).get("count_reads", ()):
                    copy_count_operation(link)
                for link in query.get("output_count_reads", ()):
                    copy_count_operation(link)
                for reader in query.get("relation_reads") or ():
                    if not isinstance(reader, dict):
                        continue
                    links = reader.get("count_reads", ())
                    for link in reader.get("join_reads", ()):
                        if link.get("operation") is not None:
                            copy_count_operation(link, join=True)
                    if not links and not (count_dependencies and reader.get("truth") in ("proven","disproven")):
                        continue
                    ref = reader["certificate"]
                    if not isinstance(ref, str) or not re.fullmatch(r"[a-f0-9]{64}", ref):
                        raise ValueError("Invalid frozen count guard certificate")
                    if ref not in count_guards:
                        transfer(Path("publication/constructed") / (ref + ".json"))
                        count_guards.add(ref)
                    for link in links:
                        copy_count_operation(link)
        ptr=Path("learning/cognitive-journal")/(e["before_ref"]+"-dispatch.json")
        dispatch = json.loads(transfer(ptr).read_bytes())
        walk(dispatch)
        journal_roots.add(dispatch["manifest"])
    if tracked and json.loads(read_public_file(public, "learning/session.json")[0]).get("knowledge_release_version") == 1:
        # A journal entry written before a killed root swap cannot authorize replay.
        cursor = json.loads(read_public_file(public, "learning/cognitive-current.json")[0])["manifest"]
        cutoff = selected[-1]["sequence"]
        frozen_root = None
        while cursor and journal_roots:
            manifest = json.loads(public_blob(public, cursor))
            journal_roots.discard(cursor)
            if frozen_root is None and cursor in receipt_roots and manifest["sequence"] <= cutoff:
                frozen_root = cursor
            cursor = manifest["parent"]
        if journal_roots or frozen_root is None:
            raise ValueError("Prefix journal references an uncommitted receipt or dispatch")
        (destination / "learning/cognitive-current.json").write_text(json.dumps({"manifest": frozen_root}))
    (destination/"events.jsonl").write_text("".join(json.dumps(x)+"\n" for x in grouped))
    return {"source":str(public.resolve()),"first":selected[0]["event_id"],"cutoff":selected[-1]["event_id"],
            "ordinary_actions":sum(bool(e["action"]["id"]) for e in selected),
            "prefix_sha256":prefix_identity(selected),"content_blobs":len(known)}


def frozen_replay_tree(root, out, verifier=None):
    runtime_file = Path("config/runtime.local.toml")
    toolchain = Path(__file__).resolve().parents[1] / "python/src/tddesc_tools/toolchain.py"
    configured = runpy.run_path(str(toolchain))["runtime_config"](root)
    paths = [runtime_file, Path("config/toolchains.toml"), Path("config/circuit-posterior.toml"),
             Path("julia/TddESCat/Project.toml"), Path("julia/TddESCat/Manifest.toml"),
             Path("tests/julia/v14_public_replay.jl")]
    for folder in ("julia/TddESCat/src", "third_party/symbolic-planners"):
        paths.extend(p.relative_to(root) for p in (root / folder).rglob("*") if p.is_file() and ".git" not in p.parts)
    worker = root / "python/compute/src/tddesc_compute"
    if not (worker / "launch.py").is_file():
        raise ValueError("Paired replay requires the controller's native compute worker")
    paths.extend(p.relative_to(root) for p in worker.rglob("*.py") if p.is_file())
    paths = sorted(paths)
    validator = Path("tests/julia/v14_public_replay.jl")
    def source_file(directory, path):
        if directory == root and path == runtime_file:
            return configured
        return verifier if verifier is not None and path == validator and directory == root else directory / path
    def identity(directory, runtime_snapshot=None):
        result = hashlib.sha256()
        for path in paths:
            source = runtime_snapshot if path == runtime_file and runtime_snapshot is not None else source_file(directory,path)
            result.update(str(path).encode() + b"\0" + hashlib.sha256(source.read_bytes()).digest())
        return result.hexdigest()
    pinned = out / "replay-source"
    start = identity(root)
    for path in paths:
        (pinned / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_file(root,path), pinned / path)
    if identity(pinned) != start or identity(root) != start:
        raise RuntimeError("The recorded source changed while freezing the paired replay")
    def unchanged():
        # The original host configuration is relevant only while freezing.
        return identity(pinned) == identity(root, pinned / runtime_file) == start

    return pinned, start, unchanged



def replay_as_solver(args):
    root, verifier, original = (Path(s) for s in args[:3])
    source_hash, expected_prefix, count, arm, repeats, cpu, julia, mode = args[3:]
    with tempfile.TemporaryDirectory(prefix="tddesc-public-replay-") as temp:
        work = Path(temp)
        source, digest, unchanged = frozen_replay_tree(root, work, verifier)
        if digest != source_hash:
            raise ValueError("Solver and verifier source snapshots disagree")
        if count == "full":
            public = original
            entries = sorted((json.loads(read_public_file(public, p.relative_to(public))[0]) for p in (public / "events").glob("*.json")),
                             key=lambda e: e["sequence"])
        else:
            entries = choose_prefix(original, int(count))
            if not entries:
                raise ValueError("The original confirmed prefix is no longer available")
            public = work / "prefix"
            freeze_prefix(original, public, entries)
        if prefix_identity(entries) != expected_prefix:
            raise ValueError("Original public receipts disagree with the verifier's prefix")
        output = work / "result.json"
        command = [julia, "--startup-file=no", "--threads=1", "--project=" + str(source / "julia/TddESCat"),
                   str(source / "tests/julia/v14_public_replay.jl"), str(public), str(output), arm, repeats]
        if mode == "controller":
            command.append("--controller")
        if not hasattr(os, "sched_setaffinity"):
            raise RuntimeError("Paired replay requires native CPU affinity on the measurement host")
        os.sched_setaffinity(0, {int(cpu)})
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", TMPDIR=str(work))
        env.pop("TDDESC_RUNTIME_CONFIG", None)
        # Each arm loads a different temporary source path. Let it read the
        # pinned dependency depots without updating their shared package cache.
        depot = work / "julia-depot"
        depot.mkdir()
        env["JULIA_DEPOT_PATH"] = os.pathsep.join((str(depot), env.get("JULIA_DEPOT_PATH", "")))
        started = time.monotonic_ns()
        env["TDDESC_PAIRED_START_NS"] = str(started)
        subprocess.run(command, cwd=work, env=env, stdout=sys.stderr, check=True)
        elapsed = (time.monotonic_ns() - started) / 1e9
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        if not unchanged():
            raise ValueError("Public replay sources changed during execution")
        rss_kib = (usage.ru_maxrss + 1023) // 1024 if sys.platform == "darwin" else usage.ru_maxrss
        report = json.loads(output.read_bytes())
        report.update(source_sha256=digest, public_prefix_sha256=expected_prefix,
                      native_cost=dict(wall_seconds=elapsed, user_seconds=usage.ru_utime,
                                       system_seconds=usage.ru_stime, peak_rss_kib=rss_kib))
        json.dump(report, sys.stdout, separators=(",", ":"))


if __name__ == "__main__":
    replay_as_solver(sys.argv[1:])

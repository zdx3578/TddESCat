"""Recover scalar claim groups from the committed pre-dispatch checkpoint.

Only the ticket and its selected forecast ports are traversed. The original
frontier supplies the training domain, including its insertion order. This
cannot show that every eligible public trial was offered to that frontier.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from struct import iter_unpack

from scripts.v14_public_prefix import _copy_json_tree, committed_action_verdicts, inspect_ledger_work, public_blob
from scripts.v18_numeric_cover import require, required_singletons, singleton_guard_columns, term_proofs
from scripts.v19_cognitive_pages import IndexedPage, decoded_page
from tests.bench.v14_numeric_process import digest


def digest_column(owner, n, blob):
    if isinstance(owner, str):
        return blob(owner)
    require(isinstance(owner, dict) and set(owner) == {"codec","blocks","sha256"}
            and owner["codec"] == "ordered-digests/1", "Invalid key column contract")
    blocks = owner["blocks"]
    require(isinstance(blocks, list) and 2 <= len(blocks) <= n and all(isinstance(b, str) for b in blocks)
            and len(set(blocks)) == len(blocks), "Repeated or missing key segments")
    pool = bytearray()
    for i, block in enumerate(blocks):
        data = blob(block)
        if not i:
            require(data and len(data)%64 == 0, "Invalid key baseline")
            size = len(data)
        else:
            extra = len(data) - 4*(len(pool)//64)
            require(extra >= 0 and extra%68 == 0 and (extra or i == len(blocks)-1), "Invalid key segment")
            size = 64*(extra//68)
        require(len(pool)+size <= n*64, "Key column overflow")
        pool.extend(data[:size])
    order = data[size:]
    require(len(pool) == 64*n and len(order) == 4*n, "Missing keys")
    seen = bytearray(n)
    keys = bytearray()
    for (pos,) in iter_unpack("<I", order):
        require(1 <= pos <= n and not seen[pos-1], "Repeated or missing key position")
        seen[pos-1] = 1
        keys.extend(pool[64*(pos-1):64*pos])
    require(sha256(keys).hexdigest() == owner["sha256"], "Ordered key column changed")
    return keys


class DispatchGraph:
    """Read just the supported scalar data shapes. Never restore or execute Julia objects."""
    def __init__(self, graph, blob, *, indexed=False):
        self.blob = blob
        self.indexed = indexed
        self.root, self.size, self.width = graph["root"], graph["nodes"], graph["page_size"]
        self.directory = graph["pages"]
        require(type(self.size) is int and self.size > 0 and self.width in (128, 1024) and
                len(self.directory) == (self.size + self.width - 1) // self.width,
                "Invalid dispatch checkpoint directory")
        self.types = json.loads(blob(graph["types"]))
        # Forecasts, schemas and expressions revisit the same pages in
        # different orders. A graph belongs to exactly one sealed dispatch.
        # Decode each touched page once, then discard it with this graph.
        self.pages = {}
        self.blocks = {}
        self.contrasts = {}
        self.role_answers = None
        self.visited = set()
        self.decodes = 0

    def node(self, ref, kind=None):
        require(isinstance(ref, list) and len(ref) == 2 and ref[0] == "ref" and
                type(ref[1]) is int and 0 < ref[1] <= self.size, "Invalid cognitive node reference")
        number = ref[1]
        page, slot = divmod(number - 1, self.width)
        if page not in self.pages:
            rows = decoded_page(self.directory[page], self.blob, self.blocks, indexed=self.indexed)
            require(isinstance(rows, (list, IndexedPage)) and len(rows) == min(self.width, self.size - page * self.width),
                    "Wrong dispatch page length")
            self.pages[page] = rows
            self.visited.add(page)
            self.decodes += 1
        row = self.pages[page][slot]
        require(isinstance(row, list) and row and (kind is None or row[0] == kind), "Unexpected dispatch node")
        return row

    def type_name(self, number):
        require(type(number) is int and 0 < number <= len(self.types), "Invalid dispatch type")
        kind = self.types[number - 1]
        require(kind[0] in ("type", "apply"), "Unsupported dispatch type")
        return kind[1]

    def struct(self, ref, name, arity):
        _, number, fields = self.node(ref, "struct")
        require(self.type_name(number) == name and len(fields) == arity, "Unexpected dispatch record layout")
        return fields

    def active_mechanism(self, ref):
        # Checkpoint generations added marginal port conditions and then
        # guard origins. Keep the original five-field archives readable.
        _, tag, fields = self.node(ref, "struct")
        require(self.type_name(tag) == "ActiveMechanism" and len(fields) in (5, 6),
                "Unexpected active mechanism layout")
        if len(fields) == 6:
            ports = self.node(fields[5], "dict")
            require(len(ports) == 3 and isinstance(ports[2], list), "Invalid marginal port conditions")
        return fields

    def count_guard(self, model, *, paired=False):
        # fit_port_conditions! only admits joint rules. A single count
        # effect cannot consume an independently fitted marginal.
        if len(model) == 6:
            require(not self.node(model[5], "dict")[2], "Marginal guard attached to a single count")
        _, tag, guard = self.node(model[1], "struct")
        # Port studies predate the origin vector. A paired comparison,
        # however, was only introduced after both fields were present.
        layouts = {(6, 10)} if paired else {(5, 9), (6, 9), (6, 10)}
        require(self.type_name(tag) == "GuardSearch" and (len(model), len(guard)) in layouts,
                "Unexpected count guard layout")
        if len(guard) == 10:
            for origin in self.vector(guard[9]):
                self.named(origin)
        return guard

    def vector(self, ref):
        _, _, dims, items, _ = self.node(ref, "array")
        require(isinstance(items, list) and dims == [len(items)], "Expected a dispatch vector")
        return items

    def _field_names(self, keys):
        if len(keys) == 2 and keys[0] == "ref" and type(keys[1]) is int:
            names = self.node(keys, "tuple")[1]
            require(all(v[0] == "symbol" for v in names), "Invalid dispatch field names")
            keys = tuple(v[1] for v in names)
        require(len(keys) == len(set(keys)) and all(isinstance(k, str) for k in keys),
                "Changed named tuple in dispatch")
        return keys

    def _named_columns(self, ref):
        _, keys, items = self.node(ref, "named")
        keys = self._field_names(keys)
        require(len(keys) == len(items), "Changed named tuple in dispatch")
        return keys, items

    def named(self, ref):
        keys, items = self._named_columns(ref)
        return dict(zip(keys, items, strict=True))

    def mapping(self, ref):
        row = self.node(ref)
        if row[0] == "answer_map":
            require(len(row) == 2, "Invalid answer map")
            return self.answer_snapshot(row[1])
        else:
            require(row[0] == "dict", "Expected dispatch dictionary")
            entries = row[2]
        require(all(isinstance(k, str) for k, _ in entries) and len(dict(entries)) == len(entries),
                "Repeated or invalid scalar dictionary key")
        return dict(entries)

    def answer_snapshot(self, ref, *, private=False):
        items = self.node(ref, "tuple")[1]
        if private and items and items[0] == ["symbol", "ordered_numeric_answers_v1"]:
            require(len(items) >= 3, "Missing private answer pages")
            cells = []
            for i, pointer in enumerate(items[1:], 2):
                part = self.node(pointer, "tuple")[1]
                require(isinstance(part, list) and 2 <= len(part) <= 64 and len(part) % 2 == 0
                        and (i == len(items) or len(part) == 64), "Invalid private answer page")
                cells.extend(part)
            items = cells
        elif private:
            require(4 <= len(items) <= 64, "Invalid private answers")
        require(len(items) % 2 == 0 and all(isinstance(v, list) and len(v) == 2 and v[0] == "symbol"
                                           and isinstance(v[1], str) for v in items[1::2]),
                "Invalid scalar answers")
        entries = list(zip(items[::2], items[1::2], strict=True))
        require(all(isinstance(k, str) for k, _ in entries) and len(dict(entries)) == len(entries),
                "Repeated or invalid scalar answer key")
        return dict(entries)

    def scalar_claims(self, ref):
        # A uniform-history restriction lives on the unconditional program
        # and applies to every guard of that program. Its row may come last.
        marked = {}
        seeds = {} if self.role_answers is not None and ref[1] not in self.role_answers else None
        for term, guard, claim in self._scalar_claims(ref):
            if seeds is not None and not self.node(guard, "tuple")[1]:
                code, ports = self.struct(term, "ScalarProgram", 2)
                ports = tuple(self.value(ports))
                if ports:
                    key = self.value(code), ports
                    require(key not in seeds, "Repeated unguarded role program")
                    seeds[key] = self.value(claim["answers"])
            if "contrast_only" in claim:
                require(type(claim["contrast_only"]) is int and not self.node(guard, "tuple")[1],
                        "Contrast on a guarded term or invalid input")
                code, ports = self.struct(term, "ScalarProgram", 2)
                key = str(self.value(code)), tuple(self.value(ports))
                require(key not in marked, "Repeated contrast restriction")
                marked[key] = claim["contrast_only"]
            yield term, guard, claim
        # Publish only after all index, palette and count checks have run.
        self.contrasts[ref[1]] = marked
        if seeds is not None:
            self.role_answers[ref[1]] = seeds

    def check_contrasts(self, ref, basis, expressions):
        if basis is None or not expressions:
            return
        if ref[1] not in self.contrasts:
            # Shifted visibility and incomplete training skip cover replay.
            # The original dispatch eligibility still has to be checked.
            for _ in self.scalar_claims(ref):
                pass
        blocked = self.contrasts[ref[1]]
        require(not any(blocked.get(key) == basis for key in expressions),
                "Scalar dispatch used a contrast-only program on its original input")

    def _scalar_claims(self, ref):
        """Expand the two factored products in the original iteration order."""
        block = self.node(ref)
        if block[0] == "dict":
            for key, record in block[2]:
                term, guard = self.node(key, "tuple")[1]
                yield term, guard, self.named(record)
            return
        require(block[0] == "scalar_claims" and len(block) in (6, 7) and
                all(isinstance(c, list) for c in block[1:]), "Invalid scalar claim layout")
        _, programs, guards, extras, indices, answers = block[:6]
        require(len(indices) == len(answers) >= 32, "Invalid scalar claim count")
        private = []
        if len(block) == 7:
            require(block[6], "Empty private answers")
            for snapshot in block[6]:
                cells = self.answer_snapshot(snapshot, private=True)
                private.append(tuple((k, v[1]) for k, v in cells.items()))
        last = 0
        suffixes = [self.named(v) for v in extras]
        for s in suffixes:
            require(tuple(s) in ((), ("cover_only",), ("numeric_cover",), ("cover_only", "numeric_cover"), ("contrast_only",))
                    and ("contrast_only" not in s or type(s["contrast_only"]) is int)
                    and isinstance(s.get("cover_only", False), bool), "Invalid claim suffix")
        for term in programs:
            self.struct(term, "ScalarProgram", 2)
        for guard in guards:
            self.node(guard, "tuple")
        # The first appearance of an ordinal can extend its column by
        # exactly one. Check all three ordinals before reading any cell.
        n_programs, n_guards, n_suffixes = len(programs), len(guards), len(suffixes)
        used_programs = used_guards = used_suffixes = 0
        seen = set()
        for slots, answer in zip(indices, answers, strict=True):
            if type(answer) is int:
                require(1 <= answer <= min(last + 1, len(private)), "Invalid private answer index")
                last = max(last, answer)
                answer = private[answer - 1]
            else:
                require(isinstance(answer, list) and len(answer) == 2 and answer[0] == "ref"
                        and type(answer[1]) is int and 0 < answer[1] <= self.size, "Invalid answer reference")
            require(isinstance(slots, list) and len(slots) == 3, "Invalid scalar claim row")
            i, j, k = slots
            require(type(i) is type(j) is type(k) is int
                    and 1 <= i <= n_programs and i <= used_programs + 1
                    and 1 <= j <= n_guards and j <= used_guards + 1
                    and 1 <= k <= n_suffixes and k <= used_suffixes + 1,
                    "Invalid scalar claim index")
            if i > used_programs:
                used_programs = i
            if j > used_guards:
                used_guards = j
            if k > used_suffixes:
                used_suffixes = k
            term, guard = programs[i - 1], guards[j - 1]
            key = (term[1], guard[1])
            require(key not in seen, "Repeated scalar claim")
            seen.add(key)
            yield term, guard, dict(answers=answer, **suffixes[k - 1])
        require(used_programs == n_programs and used_guards == n_guards and used_suffixes == n_suffixes
                and last == len(private), "Unused scalar claim column")

    def digest_pairs(self, ref):
        """Yield dictionary keys and value references without restoring Julia objects."""
        row = self.node(ref)
        require(len(row) in (3, 5) and self.type_name(row[1]) == "Dict", "Invalid pair dictionary")
        seen = set()
        if row[0] == "dict" and len(row) == 3:
            for k, v in row[2]:
                pair = tuple(self.node(k, "tuple")[1])
                require(len(pair) == 2 and all(isinstance(x, str) for x in pair) and pair not in seen,
                        "Invalid dictionary pair")
                seen.add(pair)
                yield pair, v
            return
        require(row[0] == "digest_pairs" and len(row) == 5, "Invalid digest pair table")
        slots, refs = row[3], row[4]
        require(isinstance(slots, list), "Invalid digest pair slots")
        keys = digest_column(row[2], len(slots), self.blob)
        require(isinstance(slots, list) and isinstance(refs, list) and len(slots) >= 64 and
                1 <= len(refs) <= len(slots) // 2 and len(keys) == 64 * len(slots), "Invalid digest pair layout")
        used = 0
        for i, slot in enumerate(slots):
            require(type(slot) is int and 1 <= slot <= min(used + 1, len(refs)), "Invalid digest pair index")
            used = max(used, slot)
            offset = 64 * i
            pair = (keys[offset:offset + 32].hex(), keys[offset + 32:offset + 64].hex())
            require(pair not in seen, "Duplicate digest pair")
            seen.add(pair)
            yield pair, refs[slot - 1]
        require(used == len(refs), "Unused digest pair value")

    def value(self, atom, depth=0):
        if isinstance(atom, tuple):  # Validated private answer cells, never a JSON graph node.
            return dict(atom)
        if atom is None or type(atom) in (str, bool, int):
            return atom
        require(depth < 24 and isinstance(atom, list) and atom, "Invalid nested scalar value")
        if atom[0] == "symbol":
            return atom[1]
        if atom[0] == "number":
            require(self.type_name(atom[1]) in ("BigInt", "UInt8"), "Unknown scalar integer type")
            return int(atom[2])
        record = self.node(atom)
        kind = record[0]
        if kind == "proof_column":
            require(len(record) == 3 and type(record[2]) is list, "Invalid immutable proof column")
            tag = self.type_name(record[1])
            require(tag in ("Int64", "String", "Tuple", "NamedTuple"), "Unexpected proof column type")
            entries = record[2]
            if tag in ("Int64", "String"):
                require(all(type(v) is (int if tag == "Int64" else str) for v in entries),
                        "Invalid scalar proof column cell")
                return entries.copy()
            for value in entries:
                if tag == "Tuple":
                    cells = self.node(value, "tuple")[1]
                    require(len(cells) == 2 and type(cells[0]) is str and type(cells[1]) is int,
                            "Invalid frozen guard literal")
                else:
                    row = self.named(value)
                    require(type(row.get("source")) is str, "Invalid frozen proof source")
                    if tuple(row) == ("source", "columns"):
                        child = self.node(row["columns"], "proof_column")
                        require(len(child) == 3 and self.type_name(child[1]) == "Int64",
                                "Invalid frozen proof requirement")
                    else:
                        require(tuple(row) == ("column", "source") and type(row["column"]) is int,
                                "Invalid frozen deletion witness")
            return [self.value(x, depth + 1) for x in entries]
        if kind in ("tuple", "array"):
            entries = record[1] if kind == "tuple" else self.vector(atom)
            return [self.value(x, depth + 1) for x in entries]
        if kind == "struct":
            fields = {"Window": ("x", "y", "width", "height"),
                      "MeterFace": ("box", "fill", "rim", "source"),
                      "MeterBinding": ("face", "blank", "from_end", "calibrated_at")}
            names = fields.get(self.type_name(record[1]))
            require(names is not None, "Unexpected scalar measurement record")
            mapping = dict(zip(names, record[2], strict=True))
        elif kind == "named":
            mapping = self.named(atom)
        else:
            mapping = self.mapping(atom)
        return {k: self.value(v, depth + 1) for k, v in mapping.items()}

    def receipt_claims(self, ref):
        record = self.node(ref, "struct")
        if self.type_name(record[1]) == "FrozenReceiptClaims":
            for value in self.vector(self.struct(ref, "FrozenReceiptClaims", 1)[0]):
                yield self.named(value)
            return
        columns = self.struct(ref, "SharedReceiptClaims", 5)
        templates, slots, definitions, qualifications, references = map(self.vector, columns)
        rows = [self.named(value) for value in templates]
        require(all(row.get("definition") == row.get("qualification") == row.get("query_ref") == ""
                    and type(row.get("value")) is int and "operand_digest" in row
                    and not {"open_owner", "parent_predictions", "residual_omissions",
                             "output_reads", "joint_prediction"}.intersection(row) for row in rows),
                "Invalid shared scalar template")
        for index, definition, qualification, query in zip(slots, definitions, qualifications, references, strict=True):
            require(type(index) is int and 1 <= index <= len(rows)
                    and all(type(v) is str for v in (definition, qualification, query)),
                    "Invalid shared scalar identity")
            yield dict(rows[index - 1], definition=definition, qualification=qualification, query_ref=query)

    def forecasts(self, event, decision_sha):
        run = self.named(self.named(self.root)["run"])
        ticket = self.named(run["ticket"])
        item = self.named(ticket["item"])
        require(ticket["kind"] == ["symbol", "action"] and ticket["before"] == event["before_ref"] and
                ticket["decision_sha256"] == decision_sha and self.value(item["action"]) == event["action"],
                "Scalar guards came from another dispatch ticket")
        return self.vector(item["forecasts"])

    def scalar_expression(self, term, guard, *, identify=True):
        code, ports = self.struct(term, "ScalarProgram", 2)
        owner = dict(code=str(self.value(code)), ports=self.value(ports), guard=self.value(guard))
        return owner, digest(owner) if identify else None


def term_key(expression):
    return expression["code"], tuple(expression["ports"])


def expected_proofs(rows, requested, literals, answers, attached):
    """Recompute each fully assessed term, even when both published copies are empty.

    An unfinished unconditional assessment, another guard order from the
    grammar, and a generated but unvoted expression are distinct cases.
    """
    from tests.bench.v14_numeric_process import integer_program

    generated, found = {}, {}
    vocabulary = set(map(tuple, literals))
    requested = tuple(requested)
    needed = required_singletons(requested)
    for expr in requested:
        if not expr["guard"]:
            continue
        term = term_key(expr)
        if term not in generated:
            code, ports = term
            known = answers.get(term, {})
            require(known.keys() <= {r["event"] for r in rows}, "Guard assessment escaped the training domain")
            for row in rows:
                if row["event"] not in known:
                    continue
                value = integer_program(int(code), iter(ports), row["before"], row["state"]["slots"])
                status = "unresolved" if value is None else "positive" if value == row["after"] else "counterexample"
                require(known[row["event"]] == status, "Dispatch changed a scalar conflict classification")
            generated[term] = term_proofs(rows, code, list(ports), singletons=needed[term]) if len(known) == len(rows) else {}
        key = digest(expr)
        candidate = generated[term].get(key)
        if candidate is not None and all(tuple(atom) in vocabulary for atom in expr["guard"]):
            found[key] = candidate
    require(digest(found) == digest(attached), "Dispatch lost or changed a guard for a voted scalar expression")
    return sorted(found.values(), key=lambda p: (len(p["expression"]["code"]), p["expression"]["code"],
                                                 p["expression"]["ports"], p["expression"]["guard"]))


class _GuardCovers:
    """Account for all voted proofs while iterating one authenticated frontier."""

    def __init__(self, view, frontier, expressions):
        self.view, self.frontier = view, frontier
        self.expressions = tuple(expressions)
        self.wanted = {digest(expr) for expr in self.expressions}
        self.terms = {term_key(expr) for expr in self.expressions if expr["guard"]}
        self.answers, self.attached = {}, {}
        self.factored = view.node(frontier[9])[0] == "scalar_claims"

    def observe(self, term, guard, claim, owner=None, identity=None):
        view = self.view
        if claim.get("numeric_cover") is not None:
            fields, values = view._named_columns(claim["numeric_cover"])
            if owner is None:
                owner, identity = view.scalar_expression(term, guard, identify=self.factored)
            require(("expression" in fields) != self.factored, "Unexpected expression layout")
            expr = owner if self.factored else view.value(dict(zip(fields, values, strict=True))["expression"])
            if not self.factored:
                identity = digest(expr)
            if identity in self.wanted:
                require(identity not in self.attached and expr == owner,
                        "Repeated or misassigned scalar cover in the dispatch frontier")
                self.attached[identity] = dict(view.value(claim["numeric_cover"]), expression=owner)
        if not self.terms or view.node(guard, "tuple")[1]:
            return
        code, ports = view.struct(term, "ScalarProgram", 2)
        syntax = str(view.value(code)), tuple(view.value(ports))
        if syntax in self.terms:
            require(syntax not in self.answers, "Repeated unconditional scalar term")
            self.answers[syntax] = view.value(claim["answers"])

    def verify(self, rows):
        require(self.terms <= self.answers.keys(), "A voted guard has no unconditional term")
        return expected_proofs(rows, self.expressions, self.view.value(self.frontier[7]), self.answers, self.attached)


def frontier_proofs(view, frontier, rows, expressions):
    covers = _GuardCovers(view, frontier, expressions)
    for term, guard, claim in view.scalar_claims(frontier[9]):
        covers.observe(term, guard, claim)
    return covers.verify(rows)


def historical_rows(view, frontier, instance, capacity, language):
    """Return every row in insertion order, or the first failed eligibility condition."""
    order, table = view.value(frontier[5]), view.mapping(frontier[4])
    require(order and len(order) == len(table) and set(order) == table.keys(),
            "Scalar frontier has missing or repeated training identities")
    rows = []
    for ref in order:
        row = view.value(table[ref])
        source = row.get("guard_input")
        if source is None or row["phase"] != "final" or row["before"] is None or row["after"] is None:
            return [], "incomplete_training"
        if source["instance"] != instance:
            return [], "different_instance"
        if not language.keys() <= row["state"]["features"].keys():
            return [], "missing_roles"
        require(row["capacity"] == capacity, "Scalar guard training changed its bound")
        rows.append(dict(event=ref, before=row["before"], after=row["after"], reads=row["reads"],
                         state=row["state"], meters=source["meters"]))
    return rows, None


def check_envelope(record, rows, proofs):
    require(digest(record["proofs"]) == digest(proofs) and digest(record["rows"]) == digest(rows if proofs else []),
            "Numerical guard envelope omitted, reordered or replaced original proofs or training rows")


def relevance_counts(language, slots, literals, states):
    """Check the observable basis. A missing row is never a contrasting value."""
    shapes = [digest(r["template"]) for r in language.values() if r.get("template")]
    require(len(set(shapes)) == len(shapes), "Repeated identical shape in numerical grammar")
    require(len(slots) == len(set(slots)) and len(literals) == len(set(map(tuple, literals))),
            "Duplicated count operand or predicate")
    visible, values = set(), defaultdict(set)
    for state in states:
        visible.update(name for name, n in state["slots"].items() if n != 0)
        for k, value in state["features"].items():
            values[k].add(value)
    observed = {name for state in states for name in state["slots"] if name in language}
    active = observed & visible
    require(set(slots) & language.keys() == active, "Count role was unobserved or did not wake up")
    contrasts = {(k, v) for k, group in values.items() if len(group) > 1 for v in group}
    # Previously exposed literals are still legal when a row has been
    # enriched. Only an omitted live distinction is an invalid dispatch.
    recorded = set(map(tuple, literals))
    require(contrasts <= recorded, "Missing live contrast from numerical grammar")
    return dict(role_columns=len(language), observed_operands=len(active),
                zero_operands_held=len(observed - active), contrasting_literals=len(contrasts),
                invariant_features_held=sum(len(group) == 1 and (k, next(iter(group))) not in recorded
                                            for k, group in values.items()),
                historical_literals=len(recorded - contrasts))


def verify_role_demand(rows, language, answers):
    """Rebuild seed eligibility and counterexamples from frozen input/output pairs.

    A zero-valued positive can qualify after a separate, nonzero observation.
    Missing inputs and missing target readings carry no such authority.
    """
    from tests.bench.v14_numeric_process import integer_program

    active = {k for r in rows.values() for k, value in r["state"]["slots"].items()
              if k in language and value != 0}
    positive, zeros = set(), set()
    for row in rows.values():
        x, y = row["before"], row["after"]
        if x is None or y is None:
            continue
        for k, value in row["state"]["slots"].items():
            if k not in active:
                continue
            for key, target in (((0, (k,)), value), ((4, ("", k)), x + value), ((5, ("", k)), x - value)):
                if target == y:
                    (positive if value else zeros).add(key)
    for key in positive | zeros:
        code, ports = key
        expected = {}
        for event, row in rows.items():
            x, y = row["before"], row["after"]
            val = None if x is None or y is None else integer_program(code, iter(ports), x, row["state"]["slots"])
            expected[event] = "unresolved" if val is None else "positive" if val == y else "counterexample"
        require(answers.get(key) == expected, "Count role lost a witness or changed an original counterexample")
    return dict(role_program_obligations=len(positive | zeros), role_zero_only_witnesses=len(zeros - positive),
                role_programs_without_current_support=len(answers.keys() - positive - zeros))


def count_image_reads(view, effect, fragment, *, lineage=None, singletons=None, _covers=None):
    """Rebuild each formula's inputs from its assessed rows, guard and role definitions."""
    frontier = view.struct(effect[9], "ScalarFrontier", 15)
    language = view.value(frontier[14])
    table = view.mapping(frontier[4])
    rows = {k: view.value(table[k]) for k in view.value(frontier[5])}
    current = fragment["instance"] if view.value(effect[4]) == view.value(fragment["visibility"]) else None
    recorded = {}
    programs = set()
    for image in view.vector(fragment["images"]):
        entry = view.named(image)
        expr = view.value(entry["expression"])
        programs.add(term_key(expr))
        key = digest(expr)
        require(key not in recorded, "Repeated formula in frozen count portfolio")
        recorded[key] = set(view.value(entry["reads"]))
    portfolio = set(view.value(fragment["reads"]))
    require(recorded and set().union(*recorded.values()) == portfolio, "Count portfolio lost an input")
    checked = {}
    for term, guard, claim in view.scalar_claims(frontier[9]):
        expr, key = view.scalar_expression(term, guard)
        # An unconditional assessment or malformed proof can occur on an
        # expression that never entered the portfolio. Visit it as well.
        if _covers is not None:
            _covers.observe(term, guard, claim, expr, key)
        if key not in recorded:
            continue
        answers = view.value(claim["answers"])
        require(key not in checked and rows.keys() == answers.keys() and "positive" in answers.values()
                and "counterexample" not in answers.values(), "Unqualified frozen count expression")
        reads = {r for event, row in rows.items() if answers[event] in ("positive", "outside") for r in row["reads"]}
        origins = {"training": reads.copy()} if lineage is not None else None
        roles = set(expr["ports"]) | {name for name, _ in expr["guard"]}
        proof = claim.get("numeric_cover")
        if proof is not None and next(iter(rows.values()))["guard_input"]["instance"] == current:
            published = view.named(proof)
            literals = view.value(published["literals"])
            roles.update(name for name, _ in literals)
            if singletons is not None and singleton_guard_columns(expr, literals, language):
                # Direct replay needs all historical rows and the definitions
                # of the columns used, regardless of calibration aliases.
                direct = {r for row in rows.values() for r in row["reads"]}
                for role in roles & language.keys():
                    direct.update(language[role]["reads"])
                singletons[key] = direct
            for row in rows.values():
                reads.update(row["reads"])
                if origins is not None:
                    origins["training"].update(row["reads"])
                for meter in row["guard_input"]["meters"]:
                    source = meter["face"]["source"], meter["calibrated_at"]
                    reads.update(source)
                    if origins is not None:
                        origins.setdefault("calibration", set()).update(source)
        for name in roles & language.keys():
            reads.update(language[name]["reads"])
            if origins is not None:
                origins.setdefault("roles", set()).update(language[name]["reads"])
        require(reads and reads == recorded[key], "Count expression lost or borrowed training evidence")
        display = any(k.startswith("display/") for k, _ in expr["guard"])
        checked[key] = portfolio if display else reads
        if origins is not None:
            if display:
                origins["display_portfolio"] = portfolio
            lineage[key] = origins
    require(recorded.keys() == checked.keys(), "Count expression missing from the dispatched frontier")
    view.check_contrasts(frontier[9], fragment["basis"], programs)
    return portfolio, checked


def check_count_sources(training, bases, claims, portfolio, images, *, singletons=None):
    sources = {}
    for item in bases:
        refs = set(item["reads"])
        require(training in refs and refs == sources.setdefault(item["predicate"], refs),
                "Invalid or conflicting count predicate source")
    separated = 0
    for q in claims:
        base = sources.get(q["predicate"])
        expression = digest(q["expression"])
        refs = images.get(expression)
        if singletons is not None and not q["relation_reads"] and expression in singletons:
            require(singletons[expression] <= refs, "Count source projection introduced a foreign event")
            refs = singletons[expression]
        require(base and refs and all(set(r.get("method_reads", ())) <= base for r in q["relation_reads"])
                and len(set(q["reads"])) == len(q["reads"]) and set(q["reads"]) == base | refs,
                "Count claim did not use its frozen predicate and expression sources")
        separated += bool(portfolio - set(q["reads"]))
    return separated


def check_frontier(view, effect, fragment, claims, scope):
    return _checked_frontier(view, effect, fragment, claims, scope)[:2]


def _checked_frontier(view, effect, fragment, claims, scope, *, training=None, bases=None, source_version=False):
    frontier = view.struct(effect[9], "ScalarFrontier", 15)
    language = view.value(frontier[14])
    require(scope["family"] == view.value(effect[0]) == view.value(fragment["family"]) and
            scope["before"] == fragment["basis"] and scope["instance"] == fragment["instance"] and
            digest(scope["state"]) == digest(view.value(fragment["numeric_state"])) and
            digest(scope["language"]) == digest(language) and
            digest(scope["meters"]) == digest(view.value(fragment["live_meters"])),
            "Scalar dispatch changed its operand, state or language")
    source = scope["source"]
    shifted = False
    if scope["family"] == "count":
        require(view.value(effect[1]) == source["template"] and view.value(fragment["visibility"]) == source["visibility"],
                "Count guard changed its visible support")
        shifted = view.value(effect[4]) != source["visibility"]
    else:
        require(scope["family"] == "measurement" and view.value(fragment["binding"]) == source["binding"],
                "Measurement guard changed its calibrated binding")

    images = {}
    programs = set()
    for image in view.vector(fragment["images"]):
        frozen = view.named(image)
        expr = view.value(frozen["expression"])
        programs.add(term_key(expr))
        images[digest(expr)] = view.value(frozen["value"])
    requested = {}
    for claim in claims:
        expr = claim["expression"]
        key = digest(expr)
        require(key in images and images[key] == claim["value"], "Scalar declaration never appeared in its forecast")
        requested[key] = expr
    rows, reason = ([], "shifted_visibility") if shifted else historical_rows(
        view, frontier, scope["instance"], scope["capacity"], language)
    separated = None
    if bases is None:
        proofs = frontier_proofs(view, frontier, rows, requested.values()) if rows else []
    else:
        # The count reader and cover reader expand the same claim columns
        # in the same order. Run both on every row and publish neither
        # result until the shared iterator has validated its final slots.
        covers = _GuardCovers(view, frontier, requested.values()) if rows else None
        isolated = {} if source_version else None
        portfolio, sources = count_image_reads(view, effect, fragment, singletons=isolated, _covers=covers)
        separated = check_count_sources(training, bases, claims, portfolio, sources, singletons=isolated)
        proofs = covers.verify(rows) if covers is not None else []
    view.check_contrasts(frontier[9], fragment["basis"], programs)
    check_envelope(scope["guard_covers"], rows, proofs)
    if not proofs and reason is None:
        reason = "no_applicable_cover" if any(e["guard"] for e in requested.values()) else "no_voted_guard"
    return rows, reason, separated


class _DispatchValues(DispatchGraph):
    """Read a single sealed graph. Only its internal scalar checks can see shared subtrees."""

    def __init__(self, graph, blob):
        super().__init__(graph, blob, indexed=True)
        self._scalars = {}
        self._terms = {}
        self._identities = {}
        self._names = {}

    def _field_names(self, keys):
        # Only the immutable header of this graph is shared. Arity, layout
        # and all applicable values are still checked for each named row.
        if type(keys) is list and len(keys) == 2 and keys[0] == "ref" and type(keys[1]) is int:
            if keys[1] not in self._names:
                self._names[keys[1]] = super()._field_names(keys)
            return self._names[keys[1]]
        return super()._field_names(keys)

    def scalar_expression(self, term, guard, *, identify=True):
        # A factored claim and a count portfolio can reference the same
        # program through different records. Reuse precisely the same JSON
        # inputs, including the order of ports and the authenticated guard.
        if not (identify and type(term) is list and len(term) == 2 and term[0] == "ref"
                and type(term[1]) is int and type(guard) is list and len(guard) == 2
                and guard[0] == "ref" and type(guard[1]) is int):
            return super().scalar_expression(term, guard, identify=identify)
        if term[1] not in self._terms:
            code, ports = self.struct(term, "ScalarProgram", 2)
            code, ports = str(self.value(code)), self.value(ports)
            if type(ports) is not list or not all(type(p) is str for p in ports):
                return super().scalar_expression(term, guard)
            self._terms[term[1]] = code, ports, (code, tuple(ports))
        code, ports, program = self._terms[term[1]]
        owner = dict(code=code, ports=ports, guard=self.value(guard))
        key = program, guard[1]
        if key not in self._identities:
            self._identities[key] = digest(owner)
        return owner, self._identities[key]

    def value(self, atom, depth=0):
        # Only the exact type accepted by node() can address the table. In
        # particular True must never hit node 1. A deep path must still fail
        # at the original depth limit even if a shorter path was valid.
        if type(atom) is list and len(atom) == 2 and atom[0] == "ref" and type(atom[1]) is int:
            key = atom[1], depth
            if key not in self._scalars:
                # Publish only fully decoded nodes. A cycle cannot see a
                # partial value, and all column and field checks still run.
                self._scalars[key] = super().value(atom, depth)
            return self._scalars[key]
        return super().value(atom, depth)


class NumericDispatchAudit:
    """Resolve actual dispatches from the committed head, never a superseded journal filename."""
    def __init__(self, public, head, remaining, window_snapshot=None):
        self.public, self.head, self.remaining = public, head, remaining
        self.verified = {r["event"]: r["evidence"] for r in (window_snapshot or {}).get("confirmed_actions", ())
                         if (r.get("evidence") or {}).get("dispatch")}
        self.committed = None
        self.counts = Counter()
        self.empty = Counter()

    def check(self, event, decision, scopes):
        ref = event["event_id"]
        seal = self.verified.get(ref)
        if seal is None:
            if self.committed is None:
                self.committed = committed_action_verdicts(self.public, self.head)
            work = self.committed.get(ref) or self.remaining.get(ref)
            require(work, "Scalar dispatch has no committed receipt or open root")
            seal = inspect_ledger_work(self.public, event, work, committed=ref in self.committed)
        manifest = json.loads(public_blob(self.public, seal["dispatch"]))
        require(manifest["changes"]["phase"] == "dispatch" and manifest["event"] == event["before_ref"] and
                manifest["sequence"] < event["sequence"] and
                event["dispatch"]["decision_sha256"] == seal["decision_sha256"] and
                manifest["response"] == event["dispatch"]["before_response"],
                "Scalar evidence did not precede its original receipt")
        view = _DispatchValues(manifest["graph"], lambda key: public_blob(self.public, key))
        forecasts = view.forecasts(event, seal["decision_sha256"])
        declarations = iter(decision.get("effect_declarations") or ())
        relevance = decision.get("numeric_relevance_version") == 1
        demand = decision.get("numeric_role_demand_version") == 1
        require(not demand or relevance, "Numeric role demand requires the observed grammar")
        if demand:
            view.role_answers = {}
        if relevance:
            state = view.named(view.named(view.named(view.root)["run"])["state"])
            catalog = view.struct(state["knowledge"], "OnlineKnowledge", 25)
            available = view.mapping(catalog[20])
            self.counts["catalog_roles_by_dispatch"] += len(available)
        domains = {}
        # Only this receipt's verified ordinary single-port envelopes may
        # discharge calibration. Predicate bases cannot be inferred from
        # the numerical syntax alone.
        self.direct_source_scopes = set()
        source_version = decision.get("source_capability_version") == 1
        dispatched_reads = {}
        for forecast in forecasts:
            group = view.named(forecast)
            choice = view.named(group["choice"])
            rule = view.struct(choice["model"], "JointMechanism", 11)
            effects, fragments = view.vector(rule[2]), view.vector(choice["fragments"])
            require(rule[1] == event["action"]["id"] and len(effects) == len(fragments),
                    "Dispatch forecast changed its original intervention")
            readers = defaultdict(list)
            attribution = decision.get("count_expression_reads_version", 0) == 1
            bases = view.value(choice["count_bases"]) if "count_bases" in choice else None
            require(bases is None or attribution and bases and len(effects) == 1 and
                    fragments[0] is not None, "Unregistered count predicate sources")
            for frozen in view.receipt_claims(group["claims"]):
                q = next(declarations, None)
                require(q and all(frozen[k] == q[k] for k in ("query_ref", "port", "channel", "definition",
                                                             "definition_version", "semantic_digest", "qualification")) and
                        1 <= frozen["port"] <= len(effects), "Dispatch dropped or reassigned an effect declaration")
                if bases is not None or source_version:
                    atom = frozen["reads"]
                    require(isinstance(atom, list) and len(atom) == 2 and atom[0] == "ref" and type(atom[1]) is int,
                            "Invalid original source vector")
                    if atom[1] not in dispatched_reads:
                        dispatched_reads[atom[1]] = view.value(atom)
                    require(dispatched_reads[atom[1]] == q["reads"], "Settled sources differ from dispatch")
                readers[frozen["port"]].append(q)
            for port, claims in readers.items():
                effect = view.struct(effects[port - 1], "EffectModel", 11)
                part = fragments[port - 1]
                if attribution and len(effects) == 1 and part is not None:
                    exclusions, visible = view.struct(effect[7], "CountDomain", 2)
                    eligible = (view.value(effect[0]) == "count" and visible and not view.vector(exclusions)
                                and effect[10] is None and "images" in view.named(part)
                                and group["qualification"] not in ("incomplete_effect_binding", "unresolved_joint_output",
                                                                   "competing_joint_outputs"))
                    require(eligible == (bases is not None), "Count predicate source envelope missing or misapplied")
                    if eligible:
                        require(effect[9] is not None, "Count sources lost their scalar frontier")
                if part is None or effect[9] is None or effect[10] is not None:
                    continue
                fragment = view.named(part)
                if "images" not in fragment:
                    continue
                first = claims[0]
                channel = view.value(effect[0]) + "-" + fragment["instance"]
                scope = digest([first["definition_version"], port, channel])
                require(scope in scopes and scope not in domains and
                        all(q["numeric_scope"] == scope and q["channel"] == channel and
                            q["definition_version"] == first["definition_version"] for q in claims),
                        "Scalar forecasts do not identify a unique declared scope")
                rows, reason, separated = _checked_frontier(
                    view, effect, fragment, claims, scopes[scope],
                    training=rule[4], bases=bases, source_version=source_version)
                if separated is not None:
                    self.counts["separated_count_reads"] += separated
                    self.counts["audited_count_reads"] += len(claims)
                if relevance:
                    frontier = view.struct(effect[9], "ScalarFrontier", 15)
                    language = scopes[scope]["language"]
                    evidence = {}
                    for event_id, record in view.mapping(frontier[4]).items():
                        row = view.named(record)
                        evidence[event_id] = dict(before=row["before"], after=row["after"], state=view.value(row["state"]))
                    states = [row["state"] for row in evidence.values()]
                    self.counts.update(relevance_counts(language, view.value(frontier[8]),
                                                        view.value(frontier[7]), states))
                    if demand and scopes[scope]["family"] == "count":
                        self.counts.update(verify_role_demand(evidence, language, view.role_answers[frontier[9][1]]))
                    self.counts["relevance_scopes"] += 1
                # Each row handed to another verifier must own every mutable
                # collection, including two occurrences of one frozen value.
                domains[scope] = _copy_json_tree(rows)
                if bases is not None:
                    self.direct_source_scopes.add(scope)
                self.counts["scalar_declarations"] += len(claims)
                self.counts["bound_training_rows"] += len(rows)
                self.counts["voted_proofs"] += len(scopes[scope]["guard_covers"]["proofs"])
                if reason is not None:
                    self.empty[reason] += 1
        require(next(declarations, None) is None and domains.keys() == {k for k, s in scopes.items() if "state" in s},
                "Scalar declarations do not match the original dispatch groups")
        self.counts["dispatches"] += 1
        self.counts["scopes"] += len(domains)
        self.counts["pages_read"] += len(view.visited)
        self.counts["page_decodes"] += view.decodes
        self.counts["pages_available"] += len(view.directory)
        return domains

    def report(self):
        return dict(version=1, scope="dispatched_frontiers", counts=dict(self.counts), empty_scopes=dict(self.empty))

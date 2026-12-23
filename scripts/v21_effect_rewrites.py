"""Independent proof reader for published effect programs, including nested shared calls."""

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import NamedTuple

from scripts.v14_public_prefix import read_public_file
from scripts.v21_open_programs import require
from scripts.v21_scoped_claims import digest
from tests.bench.v14_numeric_process import grounded_relation, joint_term, term_text, unpack_term
from tests.bench.v14_program_process import wire_hash


def raw(public, path):
    return read_public_file(public, path)[0]


def frozen_input(public, job, manifest, key):
    source = manifest[key + "_file"]
    name = source["path"]
    require(Path(name).name == name, "Nonlocal effect input")
    data = raw(public, job / "input" / name)
    require(len(data) == source["bytes"] and sha256(data).hexdigest() == source["sha256"],
            "Changed frozen effect " + key)
    return data if key == "config" else json.loads(data)


def read_effect_release(public, job, assessment):
    version = assessment["publication"]
    require(re.fullmatch(r"[a-f0-9]{64}", version), "Invalid effect release")
    frozen = raw(public, job / "input/manifest.json")
    payload = raw(public, Path("publication") / (version + ".json"))
    require(version == sha256(payload).hexdigest(), "Changed effect release")
    manifest, bundle = json.loads(frozen), json.loads(payload)
    require(manifest["protocol_version"] == bundle["protocol_version"] == "tddescat.learn.v3"
            and manifest["codec_version"] == "typed-free-slots.v1"
            and manifest["engine_pin"] == bundle["engine_pin"] and bundle["schema_version"] == 1
            and manifest["slot_context"] == bundle["slot_context"]
            and manifest["program_count"] == len(bundle["source_programs"])
            and manifest["config_file"]["sha256"] == bundle["policy_sha256"]
            and sha256(frozen).hexdigest() == bundle["input_sha256"]
            and manifest["library_base_version"] == bundle["base_version"]
            and manifest["job_id"] == job.name
            and manifest["evidence_snapshot_id"] == assessment["evidence_snapshot_id"] == bundle["evidence_snapshot_id"],
            "Changed effect job identity")
    for field, key in (("signature", "signature"), ("programs", "source_programs"),
                       ("origins", "origins"), ("semantic_context", "semantic_context")):
        require(digest(frozen_input(public, job, manifest, field)) == digest(bundle[key]),
                "Publication changed input " + key)
    require(bundle["semantic_context"]["intent"] == "effect", "Another reader's program")
    frozen_input(public, job, manifest, "config")
    frozen_input(public, job, manifest, "rules")
    initial = frozen_input(public, job, manifest, "initial_library")
    require(len(initial) == bundle["initial_library_count"] and
            digest(initial) == digest(bundle["library"][:len(initial)]), "Changed initial effect library")
    index = bundle["round_index"]
    require(type(index) is int and index > 0, "Invalid effect round")
    result = json.loads(raw(public, job / "output" / f"round-{index:06d}" / "result.json"))
    require(wire_hash([manifest, result]) == bundle["frozen_job_sha256"], "Changed effect job receipt")
    check_worker_output(manifest, result, bundle)
    return bundle


def check_worker_output(manifest, result, bundle):
    """Resolve temporary worker names in dependency order before comparing both proof endpoints."""
    require(result["job_id"] == manifest["job_id"] and result["input_sha256"] == bundle["input_sha256"]
            and result["round_index"] == bundle["round_index"] and result["round_committed"] is True
            and result["input_scope_complete"] is manifest["input_scope_complete"]
            and result["codec_version"] == manifest["codec_version"]
            and result["protocol_version"] == manifest["protocol_version"], "Detached effect worker result")
    names = {}
    definitions = {row["stable_id"]: row["definition"] for row in bundle["library"]}

    def rename(x):
        if isinstance(x, list):
            return [rename(v) for v in x]
        if isinstance(x, dict):
            return {k: rename(v) for k, v in x.items()}
        if isinstance(x, str):
            if x.startswith("def."):
                return "def." + names.get(x[4:], x[4:])
            return names.get(x, x)
        return x

    for row in result["definitions"]:
        name = row["temporary_name"]
        term = rename(row["body"])
        ref = "lib_" + digest([row["parameter_sorts"], row["result_sort"], term_text(term), row["semantic_digest"]])
        require(name not in names and ref in definitions and term == definitions[ref]["body"],
                "Changed temporary effect definition")
        names[name] = ref
    require(sorted(set(names.values())) == bundle["new_definition_ids"], "Unreported worker definitions")
    for key in ("calls", "proofs"):
        require(digest(rename(result[key])) == digest(bundle[key]), "Published " + key + " differ from the worker")
    text = [re.sub(r"[^()\s]+", lambda match: names.get(match[0], match[0]), v)
            for v in result["rewritten_programs"]]
    require(text == bundle["rewritten_programs"], "Changed released effect program")
    cost = dict(result["cost"])
    cost["engine_reported_post_rewrite_baseline"] = cost.pop("post_rewrite_baseline")
    require(cost == bundle["cost"], "Changed released cost")


def nodes(term, path=()):
    yield path, term
    for index, child in enumerate(term.get("args", ())):
        yield from nodes(child, path + (index,))


def address(row, key):
    value = row[key]
    require(isinstance(value, list) and all(type(i) is int and i >= 0 for i in value), "Bad syntax address")
    return tuple(value)


def node_count(term):
    return sum(1 for _ in nodes(term))


def effect_registry(bundle):
    """Only audit definitions reachable from these proofs. Other readers may own different algebras."""
    registry = {}
    for op in bundle["signature"]["operators"]:
        name = op["symbol"]
        require(name not in registry, "Duplicate operator")
        registry[name] = op
    definitions = {r["stable_id"]: r["definition"] for r in bundle["library"]}
    require(len(definitions) == len(bundle["library"]) and definitions.keys().isdisjoint(registry),
            "Ambiguous definition")
    checked, visiting = {}, set()

    def check_definition(name):
        if name in checked:
            return checked[name]
        require(name in definitions and name not in visiting, "Unresolved or cyclic effect definition")
        visiting.add(name)
        current = definitions[name]
        arity, sorts, body = current["arity"], current["parameter_sorts"], current["body"]
        require(type(arity) is int and arity == len(sorts), "Invalid effect arity")
        seen, used, dependencies = set(), set(), set()
        result = infer(body, (), sorts, (seen, used, dependencies))
        pattern = term_text(body)
        bound = term_text(body, ["$" + str(i) for i in reversed(range(arity))])
        closed = "(lam " * arity + bound + ")" * arity
        meaning = digest(sorted(used))
        require(result == current["result_sort"] and pattern == current["pattern_text"]
                and current["closed_lambda_text"] == closed and current["body_cost"] == str(node_count(body))
                and sorted(seen) == list(range(arity)) == current["parameter_reads"]
                and sorted(dependencies) == current["dependencies"] and current["semantic_digest"] == meaning
                and "lib_" + digest([sorts, result, pattern, meaning]) == name, "Changed effect definition")
        depth = 1 + max((checked[ref][3] for ref in dependencies), default=0)
        require(bundle["definition_depths"].get(name) == depth, "Changed library depth")
        visiting.remove(name)
        checked[name] = sorts, result, meaning, depth
        return checked[name]

    def infer(term, slots, parameters=(), reads=None):
        kind = term["kind"]
        if kind in ("Slot", "Param"):
            index = term["index"]
            domain = parameters if kind == "Param" else slots
            require(type(index) is int and 0 <= index < len(domain) and set(term) == {"kind", "index"},
                    "Invalid effect port")
            if kind == "Param":
                reads[0].add(index)
            return domain[index]
        if kind == "Const":
            require(set(term) == {"kind", "sort", "value"} and term["sort"] in ("Integer", "Color")
                    and type(term["value"]) is int, "Invalid effect literal")
            name = term_text(term)
        else:
            require(kind == "Call" and set(term) == {"kind", "operator", "args"}, "Malformed effect call")
            name = term["operator"]
        if name in definitions:
            inputs, output, meaning, _ = check_definition(name)
            if reads is not None:
                reads[2].add(name)
        else:
            require(name in registry, "Unknown effect operation")
            op = registry[name]
            inputs, output = op["inputs"], op["output"]
            require(op["purity"] == "pure" and op["binder_children"] == []
                    and op["read_rule"] == list(range(len(inputs))) and "descriptor" not in op,
                    "Effect reader crossed an undeclared operation")
            meaning = digest([name, ["operator-v1", inputs, output, op["read_rule"], op["semantic_version"], None]])
        if reads is not None:
            reads[1].add(meaning)
        require(inputs == [infer(arg, slots, parameters, reads) for arg in term.get("args", ())]
                and (kind != "Const" or term["sort"] == output), "Effect port sort changed")
        return output

    return definitions, infer


class Labelled(NamedTuple):
    head: dict
    children: tuple
    origins: frozenset

    def raw(self):
        if self.head["kind"] == "Call":
            return dict(self.head, args=[c.raw() for c in self.children])
        return self.head


def labelled(term, definitions, left, path=()):
    labels = frozenset([path]) if left or term.get("operator") in definitions else frozenset()
    children = tuple(labelled(c, definitions, left, path + (i,)) for i, c in enumerate(term.get("args", ())))
    return Labelled({k: v for k, v in term.items() if k != "args"}, children, labels)


def open_call(node, step, path, definitions, left):
    """Expand one checked site. Substituting the same argument twice keeps two occurrences."""
    if path:
        i = path[0]
        require(i < len(node.children), "Missing call at rewrite site")
        args = list(node.children)
        args[i] = open_call(args[i], step, path[1:], definitions, left)
        return node._replace(children=tuple(args))
    name = node.head.get("operator")
    require(name in definitions and step["kind"] == "rule" and not step["premise_refs"]
            and step["rule_id"] == "def." + name, "Unproved definition rewrite")
    supplied = [dict(parameter=i, term=arg.raw()) for i, arg in enumerate(node.children)]
    require(digest(supplied) == digest(step["substitution"]), "Effect substitution differs from actual operands")

    def replace(term, root):
        labels = node.origins if root or left else frozenset()
        if term["kind"] == "Param":
            arg = node.children[term["index"]]
            return arg._replace(origins=arg.origins | labels)
        children = tuple(replace(c, False) for c in term.get("args", ()))
        return Labelled({k: v for k, v in term.items() if k != "args"}, children, labels)

    return replace(definitions[name]["body"], True)


def recovered_sites(proof, definitions):
    # Meet the two proofs at the actual intermediate term. At each of its
    # nodes, assign the left input labels to all enclosing right calls.
    left = labelled(proof["left_term"], definitions, True)
    right = labelled(proof["right_term"], definitions, False)
    steps = proof["steps"]
    middle = next((i for i, step in enumerate(steps) if step["direction"] != "forward"), len(steps))
    for step in steps[:middle]:
        left = open_call(left, step, address(step, "site_path"), definitions, True)
    for step in reversed(steps[middle:]):
        require(step["direction"] == "reverse", "Effect proof changed direction")
        right = open_call(right, step, address(step, "site_path"), definitions, False)
    found = defaultdict(set)

    def join(a, b, enclosing):
        require(a.head == b.head and len(a.children) == len(b.children), "Rewrite did not reach the same term")
        enclosing = enclosing | b.origins
        for call in enclosing:
            found[call].update(a.origins)
        for x, y in zip(a.children, b.children, strict=True):
            join(x, y, enclosing)

    join(left, right, frozenset())
    return found


def effect_paths(term, definitions, path=()):
    if term.get("operator") == "pair":
        return [row for i, child in enumerate(term["args"])
                for row in effect_paths(child, definitions, path + (i,))]
    packed = term.get("operator") in definitions
    count = 1 + unpack_term(term_text(term), definitions).count("(pair ") if packed else 1
    return [(path, packed)] * count


def movement_projection(original, definitions, moved, calls):
    paths = effect_paths(original, definitions)
    references = set()
    for i in moved:
        path, packed = paths[i-1]
        names = {name for name, sites in calls
                 if any((source == path if packed else source[:len(path)] == path) for source in sites)}
        if not names:
            return []
        references.update(names)
    return sorted(references)


def indexed(items, n):
    grouped = [[] for _ in range(n)]
    for item in items:
        slot = item["program_index"]
        require(type(slot) is int and 0 <= slot < n, "Effect witness outside the input")
        grouped[slot].append(item)
    return grouped


def program_rules(index, proof, origins, calls, definitions, binding, version):
    ref = binding["event_ref"]
    original, output = proof["left_term"], proof["right_term"]
    source = "effects-" + ref
    sites = {}
    for item in origins:
        path = address(item, "expression_path")
        require(path not in sites, "Duplicate origin site")
        sites[path] = item
    for path, term in nodes(original):
        row = sites.get(path)
        kind = "constructed" if term.get("operator") in definitions else "observed"
        position = "occ-" + ".".join(map(str, (index, *path)))
        require(row and row["event_ref"] == ref and row["occurrence_id"] == position
                and row["support_ref"] == source == row["slot_bindings_ref"]
                and row["source_kind"] == kind and row["interpretation_ref"] == "bounded-event-effects-v1",
                "Changed occurrence, source or role binding")
    require(len(sites) == node_count(original), "Incomplete source occurrence map")
    expected = joint_term([grounded_relation(f, pair) for f, pair in
                           zip(binding["effects"], binding["role_slots"], strict=True)])
    require(unpack_term(term_text(original), definitions) == expected == unpack_term(term_text(output), definitions),
            "Effect rewrite changed the actual grounded ports")
    found = recovered_sites(proof, definitions)
    by_path = {}
    for c in calls:
        path = address(c, "call_path")
        require(path not in by_path, "Repeated effect call")
        by_path[path] = c
    linked = []
    for path, term in nodes(output):
        name = term.get("operator")
        if name not in definitions:
            continue
        call = by_path.pop(path, None)
        labels = found.get(path)
        require(call and labels and call["definition_ref"] == name and call["proof_ref"] == proof["proof_id"]
                and digest(call["argument_terms"]) == digest(term["args"])
                and sorted(call["source_occurrences"]) == sorted(sites[s]["occurrence_id"] for s in labels),
                "Missing or altered call proof")
        linked.append((name, labels))
    require(not by_path, "Unissued effect call")
    if not linked:
        return []
    references = sorted({name for name, _ in linked})
    identity = "joint-" + digest([ref, references, binding["role_slots"]])
    effects = binding["effects"]
    moved = [i for i, e in enumerate(effects, 1) if e["family"] == "translation"]
    record = dict(publication=version, index=index, source=ref, action=binding["action"],
                  proof=proof["proof_id"], rule=identity, references=references, parent=None,
                  ports=list(range(1, len(effects)+1)))
    rules = [record]
    if 0 < len(moved) < len(effects):
        projected = movement_projection(original, definitions, moved, linked)
        if projected:
            key = "joint-" + digest([identity, moved, projected])
            rules.append(dict(record, rule=key, references=projected, parent=identity, ports=moved))
    return rules


def check_release(bundle, bindings, version):
    definitions, infer = effect_registry(bundle)
    context, proofs = bundle["slot_context"], bundle["proofs"]
    slots = [r["sort"] for r in context]
    require([r["index"] for r in context] == list(range(len(slots))), "Reordered effect slot context")
    n = len(bindings)
    require(len(proofs) == len({p["proof_id"] for p in proofs}) == n ==
            len(bundle["source_programs"]) == len(bundle["rewritten_programs"]), "Effect proof coverage changed")
    originals, rewritten = 1, 1
    origins = indexed(bundle["origins"], n)
    calls = indexed(bundle["calls"], n)
    seen = set()
    rules = []
    for i, proof in enumerate(proofs):
        original, output = proof["left_term"], proof["right_term"]
        require(term_text(original) == bundle["source_programs"][i]
                and term_text(output) == bundle["rewritten_programs"][i]
                and infer(original, slots) == infer(output, slots) == "Relation", "Changed effect proof endpoints")
        require(bool(origins[i]), "Program has no source")
        ref = origins[i][0]["slot_bindings_ref"]
        require(ref not in seen and ref in bindings, "Duplicate or foreign training program")
        seen.add(ref)
        rules.extend(program_rules(i, proof, origins[i], calls[i], definitions, bindings[ref], version))
        originals += node_count(original)
        rewritten += node_count(output)
    start = bundle["initial_library_count"]
    entries = bundle["library"]
    require(type(start) is int and 0 <= start <= len(entries), "Invalid effect library boundary")
    old = sum(node_count(e["definition"]["body"]) for e in entries[:start])
    new = sum(node_count(e["definition"]["body"]) for e in entries[start:])
    total = old + new + rewritten
    expected = dict(pre_rewrite_input=originals, initial_library=old, new_definitions=new, output_programs=rewritten,
                    final_total=total, ratio_numerator=old + originals, ratio_denominator=total)
    require(all(bundle["cost"].get(k) == str(v) for k, v in expected.items()), "Changed effect cost")
    require(bundle["library_version"] == (bundle["base_version"] if start == len(entries) else
            "library-" + digest([entry["stable_id"] for entry in entries])), "Changed library identity")
    return dict(publication=version, programs=n, calls=len(bundle["calls"]), steps=sum(len(p["steps"]) for p in proofs),
                cost=expected, rules=rules)

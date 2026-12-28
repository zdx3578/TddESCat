"""Recompute typed patterns and E-Stitch expansions from their original frozen operands."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import read_public_file
from scripts.v22_health import identity, require
from tests.bench.v14_numeric_process import term_text, unpack_term


def registry(signature, definitions):
    types = {r["symbol"]: (r["inputs"], r["output"]) for r in signature["operators"]}
    require(len(types) == len(signature["operators"]), "duplicate typed operator")
    for name, definition in definitions.items():
        sorts = definition["parameter_sorts"]
        require(definition["arity"] == len(sorts) and name not in types, "changed parameter arity or name")
        types[name] = (sorts, definition["result_sort"])
    return types


def parse(source, types, slots):
    stream = iter(re.findall(r"[^()\s]+|[()]", source))

    def visit(token):
        if token == "(":
            name = next(stream, None)
            children = []
            for item in stream:
                if item == ")":
                    break
                children.append(visit(item))
            else:
                raise ValueError("unclosed source")
            require(name in types and [c[0] for c in children] == types[name][0], "source argument type")
            return types[name][1], name, tuple(children)
        if token.startswith("$"):
            require(token[1:].isdigit() and int(token[1:]) < len(slots), "unregistered source slot")
            return slots[int(token[1:])], token, ()
        require(token in types and not types[token][0], "unknown source literal")
        return types[token][1], token, ()

    term = visit(next(stream))
    require(next(stream, None) is None, "extra source terms")
    return term


def pattern(evidence, definition, types):
    """Recover the least-general pair, including repeated slot constraints, before seeing its body."""
    events, inputs, args = (evidence[k] for k in ("events", "inputs", "substitutions"))
    require(len(set(events)) == len(events) == len(inputs) == len(args) == 2, "unpaired source")
    a, b = [parse(t, types, slots) for t, slots in zip(inputs, evidence["slot_sorts"], strict=True)]
    parameters, sites = {}, []

    def compare(left, right, path):
        sort, name, children = left
        require(sort == right[0], f"incompatible type at {path}")
        if name == right[1] and not name.startswith("$"):
            if not children:
                return name
            terms = [compare(x, y, [*path, i]) for i, (x, y) in
                     enumerate(zip(children, right[2], strict=True))]
            return "(" + " ".join([name, *terms]) + ")"
        slot = parameters.setdefault((left, right), len(parameters))
        if slot == len(sites):
            sites.append(dict(sort=sort, paths=[]))
        sites[slot]["paths"].append(path)
        return "?#" + str(slot)

    text = compare(a, b, [])
    require(text == definition["pattern_text"] == term_text(definition["body"])
            and [p["sort"] for p in sites] == definition["parameter_sorts"]
            and a[0] == definition["result_sort"], "nonminimal pattern or inconsistent repeated parameter")
    for side, values in enumerate(args):
        require(len(values) == len(sites) and term_text(definition["body"], values) == inputs[side],
                f"incorrect source substitution {events[side]}")
    return sites


def walk(term, path=()):
    yield path, term
    for i, child in enumerate(term.get("args", ())):
        yield from walk(child, (*path, i))


def infer(term, types, slots, parameters=None):
    kind = term["kind"]
    if kind in ("Slot", "Param"):
        values = slots if kind == "Slot" else parameters
        i = term["index"]
        require(values is not None and type(i) is int and 0 <= i < len(values), "unbound macro variable")
        return values[i]
    if kind == "Const":
        require(types.get(term_text(term)) == ([], term["sort"]), "wrong constant type")
        return term["sort"]
    require(kind == "Call" and term["operator"] in types, "unknown expansion operator")
    args, result = types[term["operator"]]
    require([infer(t, types, slots, parameters) for t in term["args"]] == args, "wrong argument type")
    return result


def expand_step(tree, tags, step, defs, spread):
    path = tuple(step["site_path"])
    require(step["kind"] == "rule" and not step["premise_refs"] and step["rule_id"].startswith("def.")
            and all(type(i) is int and i >= 0 for i in path), "invalid expansion site")
    name = step["rule_id"][4:]
    old = {k[len(path):]: tags.pop(k) for k in list(tags) if k[:len(path)] == path}
    here = tree
    for i in path:
        here = here["args"][i]
    require(name in defs and here["kind"] == "Call" and here["operator"] == name
            and step["substitution"] == [dict(parameter=i, term=t) for i, t in enumerate(here["args"])],
            "macro step is detached from its arguments")

    def apply(body, target):
        if spread or target == path:
            tags[target].update(old.get((), ()))
        if body["kind"] == "Param":
            index = body["index"]
            for place, labels in old.items():
                if place and place[0] == index:
                    tags[(*target, *place[1:])].update(labels)
            return here["args"][index]
        if body["kind"] == "Call":
            return dict(body, args=[apply(t, (*target, i)) for i, t in enumerate(body["args"])])
        return body

    def replace(term, depth):
        if depth == len(path):
            return apply(defs[name]["body"], path)
        children = list(term["args"])
        index = path[depth]
        children[index] = replace(children[index], depth+1)
        return dict(term, args=children)

    return replace(tree, 0)


def call_origins(proof, defs, terms):
    """Map every occurrence through the proof's common expansion, preserving nested calls."""
    left, right = proof["left_term"], proof["right_term"]
    sources = defaultdict(set, {p: {p} for p, _ in walk(left)})
    labels = defaultdict(set, {p: {p} for p in terms})
    steps = proof["steps"]
    pivot = next((i for i, step in enumerate(steps) if step["direction"] == "reverse"), len(steps))
    for step in steps[:pivot]:
        require(step["direction"] == "forward", "invalid macro direction")
        left = expand_step(left, sources, step, defs, True)
    for step in reversed(steps[pivot:]):
        require(step["direction"] == "reverse", "unordered macro proof")
        right = expand_step(right, labels, step, defs, False)
    require(left == right, "first expansion mismatch in " + proof["proof_id"])
    result = defaultdict(set)
    for site, roots in sources.items():
        for n in range(len(site)+1):
            for key in labels.get(site[:n], ()):
                result[key].update(roots)
    return result


def code_cost(original, rewritten, existing, added, exception_nodes=0):
    """Count all wire nodes in one encoding. Arguments and residuals are part of the rewritten terms."""
    def size(tree):
        return sum(1 for _ in walk(tree))

    raw = 1 + sum(map(size, original))
    output = 1 + sum(map(size, rewritten)) + exception_nodes
    initial = sum(size(d["body"]) for d in existing)
    new = sum(size(d["body"]) for d in added)
    return dict(pre_rewrite_input=raw, output_programs=output, initial_library=initial,
                new_definitions=new, final_total=output+initial+new,
                ratio_numerator=raw+initial, ratio_denominator=output+initial+new)


def check_round(result, signature, slots, base, programs, origins):
    defs = {entry["stable_id"]: entry["definition"] for entry in base}
    for d in result["definitions"]:
        name = d["temporary_name"]
        require(name not in defs, "repeated temporary macro")
        types = registry(signature, defs)
        require(infer(d["body"], types, None, d["parameter_sorts"]) == d["result_sort"]
                and term_text(d["body"]) == d["pattern_text"], "changed macro body")
        defs[name] = d
    types = registry(signature, defs)
    incoming = defaultdict(dict)
    for row in origins:
        index = row["program_index"]
        site = tuple(row["expression_path"])
        require(0 <= index < len(programs) and site not in incoming[index], "repeated program occurrence")
        incoming[index][site] = row["occurrence_id"]
    require(len({x["occurrence_id"] for x in origins}) == len(origins), "duplicate source occurrence")
    calls, before, after, paid = {}, [], [], set()
    for i, (x, y, proof) in enumerate(zip(programs, result["rewritten_programs"], result["proofs"], strict=True)):
        left, right = proof["left_term"], proof["right_term"]
        require(proof["proof_id"] not in paid and x == term_text(left) and y == term_text(right)
                and infer(left, types, slots) == infer(right, types, slots)
                and incoming[i].keys() == {site for site, _ in walk(left)}, f"changed sequence {i}")
        paid.add(proof["proof_id"])
        require(unpack_term(x, defs) == unpack_term(y, defs), f"macro expansion differs at program {i}")
        terms = {p: t for p, t in walk(right) if t.get("operator") in defs}
        positions = call_origins(proof, defs, terms)
        for path, term in terms.items():
            sites = sorted(incoming[i][p] for p in positions[path])
            require(sites, "unbound compression")
            calls[i, path] = dict(program_index=i, call_path=list(path), definition_ref=term["operator"],
                                  argument_terms=term["args"], proof_ref=proof["proof_id"], source_occurrences=sites)
        before.append(left)
        after.append(right)
    for row in result["calls"]:
        key = row["program_index"], tuple(row["call_path"])
        require(calls.pop(key, None) == dict(row, source_occurrences=sorted(row["source_occurrences"])),
                f"unpaid macro call {key}")
    require(not calls, "missing replacement call")
    cost = code_cost(before, after, (x["definition"] for x in base), result["definitions"])
    require(all(result["cost"][k] == str(v) for k, v in cost.items()), "changed sequence cost")
    return cost


def job_report(public, source, output):
    """Verify each committed round once. Only the final checkpoint supplies the replacement population."""
    def fetch(name):
        return read_public_file(public, name)[0]

    def get(field):
        desc = manifest[field + "_file"]
        require(Path(desc["path"]).name == desc["path"], "foreign job input")
        data = fetch(source / desc["path"])
        require(desc["sha256"] == sha256(data).hexdigest() and len(data) == desc["bytes"], "altered " + field)
        return json.loads(data)

    source, output = Path(source), Path(output)
    data = fetch(source / "manifest.json")
    manifest, sha = json.loads(data), sha256(data).hexdigest()
    require(manifest["protocol_version"] == "tddescat.learn.v3" and manifest["codec_version"] == "typed-free-slots.v1",
            "unknown job")
    programs, base, origins = get("programs"), get("initial_library"), get("origins")
    inputs = get("signature"), [s["sort"] for s in manifest["slot_context"]], base, programs, origins
    context = get("semantic_context")
    require(len(programs) == manifest["program_count"], "wrong sequence population")
    parent, last, terminal, previous, verified = None, None, False, [], 0
    for folder in sorted((public/output).glob("round-*")):
        if not re.fullmatch(r"round-\d{6,}", folder.name):
            continue
        verified += 1
        directory = output/folder.name
        require(not terminal and folder.name == f"round-{verified:06d}", "missing or repeated search round")
        raw = fetch(directory/"manifest.json")
        checkpoint = json.loads(raw)
        payload = fetch(directory/"result.json")
        require(checkpoint["result_sha256"] == sha256(payload).hexdigest()
                and checkpoint["result_bytes"] == len(payload), "changed checkpoint")
        result = json.loads(payload)
        for item in (checkpoint, result):
            require(item["round_index"] == verified and item["input_sha256"] == sha
                    and item["parent_checkpoint_sha256"] == parent, "swapped search prefix")
        require(result["job_id"] == manifest["job_id"] and result["input_scope_complete"] is manifest["input_scope_complete"]
                and all(result[k] is True for k in ("round_committed", "apply_complete", "match_support_exact",
                                                    "saturation_complete", "search_exhausted")), "partial search result")
        terminal = result["round_outcome"] == "no_positive_gain"
        defs = result["definitions"]
        require(result["round_outcome"] in ("no_positive_gain", "definition_accepted")
                and defs[:len(previous)] == previous and len(defs) == len(previous)+int(not terminal),
                "inconsistent prefix definitions")
        cost = check_round(result, *inputs)
        require(cost["final_total"] <= (last["final_total"] if last else cost["ratio_numerator"]),
                "negative gain accepted")
        previous, parent, last = defs, sha256(raw).hexdigest(), cost
    summary = json.loads(fetch(output/"learning-summary.json")) if (public/output/"learning-summary.json").is_file() else None
    complete = bool(summary and summary["termination_reason"] == "verified_compression_fixed_point")
    if summary:
        saved = dict(round_index=verified, sha256=parent) if verified else None
        require(summary["input_sha256"] == sha and summary["last_checkpoint"] == saved
                and summary["fixed_point"] is complete and summary["accepted_definitions"] == len(previous)
                and summary["search_rounds"] >= verified and
                (not complete or terminal and manifest["input_scope_complete"] and summary["interrupted_phase"] is None
                 and summary["search_rounds"] == verified), "unproved fixed point")
    calls = [] if not verified else [
        [c["program_index"], c["call_path"], c["definition_ref"], identity(c["argument_terms"]), c["proof_ref"]]
        for c in sorted(result["calls"], key=lambda c: (c["program_index"], c["call_path"]))]
    return dict(job=manifest["job_id"], source=sha, snapshot=manifest["evidence_snapshot_id"],
                intent=context["intent"], consumer=context["consumer"], reads=context["obligation_refs"],
                programs=len(programs), checkpoint=parent, verified=verified, terminal=terminal, complete=complete,
                reason=summary["termination_reason"] if summary else "unsealed",
                calls=calls, definitions=len(previous), cost=last)

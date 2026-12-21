"""Recover guard join readers from the selected public expression, never from execution alone."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import read_public_file
from tests.bench.v14_numeric_process import term_text, unpack_term
from tests.bench.v16_relation_evidence import guard_operand_rows


def require(condition, message):
    if not condition:
        raise ValueError(message)


def join_coverage(terms, links, request, definitions):
    """The inner pair node is physically absent only on a fused delivery."""
    covered, unique = set(), set()
    for link in links:
        kind, raw, operation = link["kind"], link["term"], link["operation"]
        term = unpack_term(raw, definitions)
        identity = kind, raw, operation
        require(set(link) == {"kind","term","operation","request"} and link["request"] == request
                and term in terms and identity not in unique and kind in ("binary_join","three_join","unpriced")
                and (operation is None if kind == "unpriced" else isinstance(operation,str)
                     and re.fullmatch(r"[a-f0-9]{64}",operation)),
                "Guard changed a join term, operation, or bound request")
        unique.add(identity)
        covered.add(term)
        if kind == "three_join":
            child = terms[term]["operands"][0]
            inner = term_text(child, ["$0"])
            require(inner in terms, "Three-input delivery does not contain its claimed inner join")
            covered.add(inner)
    require(covered == terms.keys(), "Guard omitted a required join dependency")


def operation_reader(public, before):
    from tests.bench.v14_program_process import checked_join_maintenance, checked_join_operation, checked_three_join

    @lru_cache(maxsize=4)
    def original(ref):
        require(isinstance(ref,str) and re.fullmatch(r"[a-f0-9]{64}",ref), "Invalid join operation address")
        raw, _ = read_public_file(public, Path("learning/operations")/(ref+".json"))
        record = json.loads(raw)
        require(sha256(raw).hexdigest() == ref and record["family"] == "relations" and record["cutoff"] == before
                and record["operation"] in ("Join", "JoinFragment"), "Join operation changed its source or cutoff")
        return record

    def load(ref, *, kinds):
        record = original(ref)
        require(record["operation"] in kinds, "Join reader changed the selected physical operation")
        return record["body"], before

    @lru_cache(maxsize=4)
    def checked(kind, ref):
        if kind == "three_join":
            info, _ = load(ref, kinds=("JoinFragment",))
            checked_three_join(info, before)
            require(info["fragment"]["version"] in ("exact-row-triples/v2", "exact-row-triples/v3"), "Unversioned three-input delivery")
            return info, info["fragment"]
        info, _ = load(ref, kinds=("Join",))
        checked_join_operation(info)
        checked_join_maintenance(ref, load, {before: 0})
        return info, info["join"]["maintenance"]

    return checked


def binary_join_work(left, right, shared):
    # Count pairs before inequality filters and projection. A materialized
    # product can be quadratic even if it projects to a single output row.
    postings = Counter(tuple(row[j] for _,j in shared) for row in right)
    pairs = sum(postings[tuple(row[i] for i,_ in shared)] for row in left)
    return len(left) + len(right) + 2*pairs


def checked_guard_joins(links, terms, operators, definitions, tables, view, before, program, read):
    from tests.bench.v14_program_process import semantic_digest

    scope = ["visible-frame",before,"components-exact",view,"before"]
    request = semantic_digest([scope,1,0,["SceneBefore"],"observation",program,[None]])
    join_coverage(terms, links, request, definitions)
    for link in links:
        kind = link["kind"]
        term = unpack_term(link["term"], definitions)
        args = terms[term]["operands"]
        if kind == "unpriced":
            left, right = (guard_operand_rows(arg,[None],operators,definitions,tables) for arg in args)
            require(binary_join_work(left,right,terms[term]["layout"]["shared"]) > 4096,
                    "A bounded guard join lost its mandatory operation")
            continue
        info, metadata = read(kind,link["operation"])
        if kind == "three_join":
            args = [*args[0]["args"],args[1]]
        require(info["scope"] == scope and metadata["request"]["ref"] == request
                and metadata["request"]["program"] == program and metadata["term"] == link["term"]
                and all(t["role"] == "observation" and t["closed"] is True and t["witnesses_complete"] is True
                        and all(r["valid"] is True and r["sources"] == [before] for r in t["rows"])
                        for t in [*info["inputs"],info["output"]]),
                "Guard join used a different scene, program, or unread proof")
        for expr, operand in zip(args,info["inputs"],strict=True):
            expected = guard_operand_rows(expr,[None],operators,definitions,tables)
            require(set(expected) == {tuple(row["values"]) for row in operand["rows"]},
                    "Guard join operand differs from its original bound scene")


def join_consumption(reads, adopted, statuses):
    """Count physical references once while preserving separate ports and confirmed interventions."""
    totals = Counter()
    deliveries = set()
    for address in reads:
        question, _, _, _, _, kind, operation = address
        if kind == "unpriced":
            totals["unpriced_terms"] += 1
            continue
        deliveries.add((kind,operation))
        totals[kind+"_read"] += 1
        if question in adopted:
            totals[kind+"_adopted"] += 1
            status = statuses.get(question, "unknown")
            outcome = status if status in ("supported","refuted") else "unresolved"
            totals[kind+"_"+outcome] += 1
    totals.update(kind+"_deliveries" for kind, _ in deliveries)
    return totals, deliveries


def guard_program(row, packet, candidate, *, version=1):
    """Verify a folded program against the original published definition at the same scene slot."""
    from tests.bench.v16_relation_evidence import guard_registry

    program = candidate["program"]
    operators, definitions = guard_registry(packet,candidate["entry"])
    frozen = row.get("guard_program")
    if frozen is None:
        return program, operators, definitions
    replacement, entries = frozen["program"], frozen["entries"]
    fields = {"program","entries","publication"} if version == 2 else {"program","entries"}
    require(set(frozen) == fields and (row.get("join_reads") or row.get("count_reads"))
            and replacement != program and isinstance(entries,list), "Invalid folded guard carrier")
    refs = {e["stable_id"] for e in entries}
    require(len(refs) == len(entries) and all(set(e) == {"stable_id","definition"} for e in entries),
            "Guard fold contains duplicate or unbound definitions")
    bound = dict(packet, definition_library=[*packet.get("definition_library",()), *entries])
    _, active = guard_registry(bound, candidate["entry"])
    def meaning(definition):
        # A construction starts at fn_0. The same typed body may be
        # discovered again in a later E-Stitch round under another local name.
        body = dict(definition)
        if "temporary_name" in body:
            local = body["temporary_name"]
            require(isinstance(local,str) and re.fullmatch(r"fn_(?:0|[1-9][0-9]*)",local),
                    "Invalid temporary guard name")
            body["temporary_name"] = "fn_0"
        return json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(",",":"))

    require(all(meaning(active[k]) == meaning(d) for k,d in definitions.items()) and
            all(meaning(active[e["stable_id"]]) == meaning(e["definition"]) for e in entries),
            "Guard fold replaced an original definition")

    used = set()
    tokens = iter(re.findall(r"[^()\s]+|[()]",replacement))

    def parse():
        token = next(tokens,None)
        if token == "$0":
            return token,"SceneBefore"
        require(token == "(", "Guard fold changed its scene parameter")
        name = next(tokens,None)
        if name in active:
            require(name in refs, "Guard call is absent from the frozen library")
            used.add(name)
            inputs, result = active[name]["parameter_sorts"], active[name]["result_sort"]
        else:
            require(name in operators, "Guard fold introduced a new primitive")
            inputs, result = operators[name]["inputs"], operators[name]["output"]
        args = []
        for expected in inputs:
            arg, actual = parse()
            require(actual == expected, "Folded guard changed an operand type")
            args.append(arg)
        require(next(tokens,None) == ")", "Folded guard changed a call arity")
        return "("+" ".join([name,*args])+")",result

    body, sort = parse()
    require(next(tokens,None) is None and body == replacement and sort == candidate["entry"]["definition"]["result_sort"],
            "Folded guard has the wrong root, result type or spelling")
    pending = list(used)
    while pending:
        for parent in active[pending.pop()]["dependencies"]:
            if parent not in used:
                used.add(parent)
                pending.append(parent)
    require(used == refs and unpack_term(replacement,active) == unpack_term(program,definitions),
            "Guard fold changed the original expression or its dependency closure")
    return replacement, operators, active


def fold_root(bundle, packet, candidate, frozen):
    """Derive the worker's actual program position from the original comparison order."""
    from tests.bench.check_relation_input import relation_work_identity

    certificate = packet["certificate"]
    examples, candidates = certificate["comparison"], certificate["candidates"]
    width = len(examples)
    inputs, outputs = bundle["source_programs"], bundle["rewritten_programs"]
    context = bundle["semantic_context"]
    base = bundle["initial_library_count"]
    require(width > 0 and len(inputs) == len(outputs) == len(candidates)*width
            and len(bundle["slot_context"]) == width and all(
                s["index"] == i and s["sort"] == "SceneBefore" and s["time_role"] == "before"
                for i,s in enumerate(bundle["slot_context"]))
            and type(base) is int and 0 <= base <= len(bundle["library"])
            and context["intent"] == "relation" and context["consumer"] == "relation-predicate"
            and context["obligation_refs"] == list(dict.fromkeys(e["event_ref"] for e in examples))
            and bundle["evidence_snapshot_id"] == relation_work_identity(
                packet["certificate_sha256"], inputs, width, bundle["library"][:base]),
            "Folded program is outside the original guard learning job")
    index = candidates.index(candidate)*width
    origins = sorted((r for r in bundle["origins"] if not r["expression_path"]),
                     key=lambda r:r["program_index"])
    require(len(origins) == len(inputs) and all(
            row["program_index"] == n and row["event_ref"] == examples[n%width]["event_ref"]
            and row["slot_bindings_ref"] == row["support_ref"] == examples[n%width]["before_ref"]
            and row["interpretation_ref"] == "observed-guard-v1" for n,row in enumerate(origins)),
            "Published fold changed a training observation or role binding")
    by_ref = {e["stable_id"]:e["definition"] for e in bundle["library"]}
    require(len(by_ref) == len(bundle["library"]) and outputs[index] == frozen["program"]
            and all(by_ref.get(e["stable_id"]) == e["definition"] for e in frozen["entries"])
            and unpack_term(inputs[index],by_ref) == unpack_term(outputs[index],by_ref),
            "Guard did not use its published rewrite or exact dependencies")
    return index


def fold_reader(public, event):
    """A later current.json cannot repair a missing publication at dispatch."""
    from scripts.v14_public_prefix import public_blob

    @lru_cache(maxsize=2)
    def publication(ref):
        require(isinstance(ref,str) and re.fullmatch(r"[a-f0-9]{64}",ref), "Invalid guard publication address")
        raw, _ = read_public_file(public,Path("publication")/(ref+".json"))
        require(sha256(raw).hexdigest() == ref, "Dispatch guard publication changed")
        return json.loads(raw)

    @lru_cache(maxsize=1)
    def head():
        name = Path("learning/cognitive-journal")/(event["before_ref"]+"-dispatch.json")
        pointer = json.loads(read_public_file(public,name)[0])
        epoch = json.loads(public_blob(public,pointer["manifest"]))
        require(epoch["event"] == event["before_ref"] and epoch["changes"]["phase"] == "dispatch"
                and epoch["sequence"] < event["sequence"], "Guard fold did not freeze its dispatch epoch")
        return epoch["knowledge_release"]["library"]["publication"]

    def read(packet, candidate, frozen):
        ref = frozen["publication"]
        current = head()
        bundle = publication(ref)
        require(ref == current or publication(current)["applied_jobs"].get(bundle["frozen_job_sha256"]) == ref,
                "Guard used a publication outside the original dispatch chain")
        return ref, fold_root(bundle, packet, candidate, frozen)

    return read

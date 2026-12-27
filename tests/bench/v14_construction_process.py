"""Constructive learning observations from original public events and actual consumers."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import product
import math
from hashlib import sha256
from pathlib import Path
import json
import re
import zlib

from scripts.v14_public_prefix import read_public_decision, read_public_decision_and_prediction
from tests.bench.v14_numeric_process import construction_sources, grounded_inputs, unpack_term, digest, load, observe as observe_numeric
from tests.bench.v14_numeric_process import binding_read, components as public_components, scoped_read, check_guard_witness_closure
from scripts.check_v13_process import public_response
from tests.bench.v16_relation_evidence import component_relations, composed_guard_evidence

IDS=("P26","P27","P32","P40","P42","compression_preservation_and_cost","open_definition_reuse","public_domain_revision")


def components(frame, diagonal):
    steps=[(0,1),(0,-1),(1,0),(-1,0)]
    if diagonal:
        steps += [(1,1),(1,-1),(-1,1),(-1,-1)]
    free={(x,y) for y,row in enumerate(frame) for x in range(len(row))}
    owner={}
    parts=[]
    while free:
        x,y=free.pop()
        color=frame[y][x]
        search=[(x,y)]
        for a,b in search:
            owner[a,b]=len(parts)
            for dx,dy in steps:
                p=a+dx,b+dy
                if p in free and frame[p[1]][p[0]]==color:
                    free.remove(p)
                    search.append(p)
        parts.append((color,set(search)))
    return owner,parts,steps


def incidence(frame, grouping, support):
    owner,parts,steps=grouping
    cells={(x,y) for x,y,c in support if (x,y) in owner and frame[y][x]==c}
    ids={owner[p] for p in cells}
    if len(cells)!=len(support) or not ids or set().union(*(parts[i][1] for i in ids))!=cells:
        return "?"*16
    colors={parts[owner[p]][0] for x,y in cells for dx,dy in steps for p in [(x+dx,y+dy)]
            if p in owner and owner[p] not in ids}
    return "".join("1" if c in colors else "0" for c in range(16))


def bound_incidence(frame, grouping, connectivity, binding):
    if "count_domain" not in binding and not binding.get("grouping"):
        return incidence(frame, grouping, binding["support"])
    subject, tables = component_relations(frame, grouping, connectivity, binding, binding.get("count_domain"))
    if subject is None:
        return "?" * 16
    adjacent = {other for root, other in tables[f"adjacent-{connectivity}"] if root == subject}
    pigments = {color for role, color in tables[f"color-{connectivity}"] if role in adjacent}
    return "".join("1" if c in pigments else "0" for c in range(16))


def check_factor(view):
    objects,attrs,rows=view["objects"],view["attributes"],view["rows"]
    if len(set(objects))!=len(objects) or len(set(attrs))!=len(attrs) or len(rows)!=len(objects):
        raise ValueError("Incidence domain has duplicate or missing members")
    cells={(o,a):r[j] for o,r in zip(objects,rows,strict=True) for j,a in enumerate(attrs)}
    if any(len(r)!=len(attrs) for r in rows) or set(cells.values())-{"0","1","?"}:
        raise ValueError("Partial incidence uses an invalid truth or shape")
    concepts=[]
    for seed in view["seeds"]:
        if not seed:
            continue
        intent=[a for a in attrs if all(cells[o,a]=="1" for o in seed)]
        if not intent:
            continue
        extent=[o for o in objects if all(cells[o,a]=="1" for a in intent)]
        possible=[o for o in objects if all(cells[o,a]!="0" for a in intent)]
        c={"extent":extent,"intent":intent,"possible":possible}
        if c not in concepts:
            concepts.append(c)
    if concepts!=view["concepts"]:
        raise ValueError("Closure, known extent or possible extent differs from the real incidence")
    covered={(o,a) for f in view["factors"] for o in f["extent"] for a in f["intent"]}
    yes={k for k,v in cells.items() if v=="1"}
    if (covered | set(map(tuple,view["residual"])) != yes or covered-set(yes) or
            set(map(tuple,view["negative"]))!={k for k,v in cells.items() if v=="0"}):
        raise ValueError("Boolean rectangles lost explicit false, unknown or residual cells")
    return set(cells.values())


def raw_factor_view(source,events,rec,cache):
    view=rec["view"]
    for expected,role in zip(view["rows"],rec["operands"],strict=True):
        e=events.get(role["event"])
        if e is None or e["before_ref"]!=role["before"]:
            raise ValueError("Factor row uses a different intervention")
        k=role["before"],4 if "count_domain" in role else rec["connectivity"]
        if k not in cache:
            frame=public_response(source,events[k[0]])["frame"][-1]
            cache[k]=frame,components(frame,k[1]==8)
        frame,parts=cache[k]
        if bound_incidence(frame,parts,rec["connectivity"],role)!=expected:
            raise ValueError("Factor incidence differs from the original component neighbourhood")
    return check_factor(view)


def check_extent_inversion(rec, comparison, candidates):
    proof = rec.get("inversion")
    if proof is None:
        if any("derived_extent" in c for c in candidates):
            raise ValueError("Missing original extent")
        return
    labelled = [i for i, r in enumerate(comparison, 1) if r["verdict"] != "unknown_truth"]
    rows = [rec["view"]["rows"][i - 1] for i in labelled]
    if rec["labelled"] != labelled or any("?" in r for r in rows):
        raise ValueError("Extent changed its known domain")
    labels = [comparison[i - 1]["verdict"] == "proven" for i in labelled]
    positive = [i for i, y in enumerate(labels, 1) if y]
    negative = [i for i, y in enumerate(labels, 1) if not y]
    common = [j for j in range(1, 17) if all(rows[i - 1][j - 1] == "1" for i in positive)]
    excluded = []
    for i in negative:
        missing = [j for j in common if rows[i - 1][j - 1] == "0"]
        excluded.append(dict(row=i, certain=missing, possible=missing))
    if (proof["positive"] != positive or proof["negative"] != negative or proof["exclusions"] != excluded
            or proof["certain"] != common or proof["possible"] != common or proof["unlabelled"]):
        raise ValueError("Wrong extent or negative witnesses")
    # Expand only uncovered rows. No solver candidate or claimed minimum is used.
    choices = {frozenset()}
    for entry in excluded:
        must = set(entry["certain"])
        expanded = {p | {j} for p in choices for j in must}
        choices = {p for p in expanded if not any(q < p for q in expanded)}
    if {frozenset(r["selected"]) for r in proof["alternatives"]} != choices:
        raise ValueError("Inclusion-minimal extent alternatives changed")
    if bool(choices) != (proof["status"] == "covered") or len(choices) != len(proof["alternatives"]):
        raise ValueError("Incorrect extent resolution")
    if proof["status"] == "language_gap":
        first = next(e["row"] for e in excluded if not e["possible"])
        if proof["witness"] != [first] or {rows[i-1] for i in positive} & {rows[i-1] for i in negative}:
            raise ValueError("Conflicting bindings cannot be repaired with the old columns")
    for answer in proof["alternatives"]:
        expected = [dict(column=j, row=next(e["row"] for e in excluded
                                           if set(e["certain"]).intersection(answer["selected"]) == {j}))
                    for j in answer["selected"]]
        if expected != answer["deletion"] or answer["inputs"] != answer["selected"] or answer["cost"] != len(expected):
            raise ValueError("Extent lost an original deletion witness")
    for candidate in candidates:
        derived = candidate.get("derived_extent")
        if derived is None:
            continue
        a, b = derived["columns"]
        if (choices or proof["status"] != "language_gap" or derived["op"] not in ("either", "exactly_one")
                or not 1 <= a < b <= 16 or derived["growth"] != dict(information=False, expressiveness=True)):
            raise ValueError("Derived predicate claimed a spurious language gain")
        values = [int(r[a - 1]) + int(r[b - 1]) for r in rows]
        observed = [n > 0 if derived["op"] == "either" else n == 1 for n in values]
        for i, read in zip(labelled, derived["reads"], strict=True):
            operand = rec["operands"][i - 1]
            support = sorted(operand["support"])
            if operand.get("grouping"):
                support = dict(support=support, grouping=operand["grouping"])
            if read != [operand["before"], operand["event"], support]:
                raise ValueError("Derived predicate borrowed another binding")
        if values != derived["values"] or observed != labels or derived["old_counterexample"] != proof["witness"]:
            raise ValueError("Derived predicate changed the labelled extent")


def policy_atom_reader(public,events,op):
    eid=op["event"]
    packet=public_response(public,events[eid])
    frame=packet["frame"][-1]
    owner,parts,_=components(frame,False)
    areas=Counter(digest(sorted((u-min(x for x,y in cells),v-min(y for x,y in cells),color) for u,v in cells))
        for color,cells in parts if len(cells)*4<=len(frame)*len(frame[0]))
    def value(a):
        k=a["kind"]
        if k=="all":
            cells=[value(part) for part in a["members"]]
            return False if False in cells else None if None in cells else True
        if k=="previous_command":
            from tests.bench.v14_policy_evidence import previous_command
            command=previous_command(packet)
            return None if command is None else a["value"]==command
        if k=="available_action":
            return a["value"] in packet["available_actions"]
        if k=="previous_action":
            return a["value"]==events[eid]["action"]["id"]
        if k=="color_present":
            return any(a["value"]==p for p,c in parts)
        if k=="shape_count_at_least":
            return areas[a["shape"]]>=a["threshold"]
        if k!="relative_component_color":
            raise ValueError("Unsupported source policy factor")
        bound=op["support"][a["port"]-1] if len(op["support"])>=a["port"] else None
        if not bound or any((x,y) not in owner or frame[y][x]!=c for x,y,c in bound):
            return None
        u=min(x for x,y,c in bound)+a["offset"][0];v=min(y for x,y,c in bound)+a["offset"][1]
        if (u,v) not in owner:
            return None
        color,cells=parts[owner[u,v]]
        offsets={(x-u,y-v) for x,y in cells}
        return color==a["color"] if (min(x for x,y in cells),min(y for x,y in cells))==(u,v) and offsets==set(map(tuple,a["offsets"])) else None
    return value


def raw_policy_view(public,events,rec):
    atoms,view=rec["atoms"],rec["view"]
    if any(digest(v)!=k for k,v in atoms.items()) or set(atoms)!=set(view["attributes"]):
        raise ValueError("Policy vocabulary changed between source and factorization")
    for row,op in zip(view["rows"],rec["operands"],strict=True):
        value=policy_atom_reader(public,events,op)
        actual=[value(atoms[k]) for k in view["attributes"]]
        if row!="".join("?" if v is None else "1" if v else "0" for v in actual):
            raise ValueError("Policy factor row differs from the original response and role binding")
    return check_factor(view)


def policy_training_columns(rec):
    """Rebuild the SyGuS vocabulary in the ordering of the frozen incidence."""
    view=rec["view"]
    labels,attrs=view["seeds"],view["attributes"]
    n=len(view["rows"])
    if (attrs!=sorted(attrs) or view["objects"]!=list(range(1,n+1)) or len(labels)!=2 or
            not all(labels) or labels[0]+labels[1]!=view["objects"] or
            any(a["kind"] in ("all","previous_command") for a in rec["atoms"].values())):
        raise ValueError("Invalid original training partition")
    answers=[i in labels[0] for i in view["objects"]]
    defs=[]
    rows=[[] for _ in answers]
    for i,key in enumerate(attrs):
        column=[r[i] for r in view["rows"]]
        if set(column)=={"0","1"}:
            defs.append(rec["atoms"][key])
            for row,v in zip(rows,column,strict=True):
                row.append(v=="1")
    for c in view["concepts"]:
        if len(c["intent"])>=2 and c["possible"]==c["extent"] and len(c["extent"])<n:
            defs.append(dict(kind="all",members=[rec["atoms"][k] for k in c["intent"]]))
            for i,row in enumerate(rows,1):
                row.append(i in c["extent"])
    return rows,answers,defs


def checked_command_cover(rows,answers,commands,history):
    """Replay every formerly indistinguishable pair and the private witness of each selected test."""
    from scripts.v14_public_validation import minimal_distinction_cover

    domain=sorted(set(map(tuple,commands)))
    index={cmd:i for i,cmd in enumerate(domain,1)}
    clauses,sources=[],[]
    for j,(row,answer,command) in enumerate(zip(rows,answers,commands,strict=True)):
        for i in range(j):
            if answers[i]!=answer and rows[i]==row:
                a,b=index[tuple(commands[i])],index[tuple(command)]
                clauses.append([] if a==b else [a,b])
                sources.append([i+1,j+1])
    cover=minimal_distinction_cover(clauses,sources)
    if not clauses or digest(history)!=digest(dict(domain=domain,cover=cover)):
        raise ValueError("Policy command cover differs from original conflicts or deletion witnesses")
    if cover["unresolved"]:
        return None
    return [domain[k-1] for k in cover["selected"]]


def checked_policy_determinacy(public,sequence,cutoff,layout,*,training=None,rejected=None):
    from tests.bench.v14_policy_evidence import checked_view_conflict,logic,previous_command
    rec,proof=layout["incidence"],layout["determinacy"]
    version=proof["version"]
    if (type(version) is not int or version not in (1,2,3,4) or proof["domain"]!="observed_policy_rows"
            or (version>=2)!=("history" in proof) or (version>=3)!=("projection" in proof)
            or (version==4)!=("partition" in proof)):
        raise ValueError("Unsupported policy determination scope")
    train=[op["event"] for op in rec["operands"]]
    held=[op["event"] for op in proof["held_out"]]
    if rejected is None and not set(train+held)<=set(training):
        raise ValueError("A policy omitted dependencies of its training or held-out guard reads")
    expected=(True,False)
    if version==4:
        from scripts.v21_policy_sources import check_partition
        fit,withheld=check_partition(public,sequence,cutoff,proof["partition"],training=training)
        if (not fit or [r["event"] for r in fit]!=train or [r["event"] for r in withheld]!=held):
            raise ValueError("A guard changed its training or held-out sources")
        expected=tuple(r["positive"] for r in withheld)
    if ((version<4 and len(held)!=2) or len(set(held[:2]))!=2 or set(train)&set(held) or
            any(e not in sequence or sequence[e]>sequence[cutoff] for e in train+held)):
        raise ValueError("Policy training and held-out sources overlap or lie outside the available prefix")
    events={e:load(public/"events"/(e+".json")) for e in set(train+held)}
    raw_policy_view(public,events,rec)
    rows,answers,defs=policy_training_columns(rec)
    if version==4 and answers!=[r["positive"] for r in fit]:
        raise ValueError("Policy labels differ from the source partition")
    first,refined,rewrite=proof["initial"],proof["refined"],proof["rewrite"]
    history=proof.get("history")
    if proof.get("projection") is not None and (
            first["status"]!="determined" and (refined or {}).get("status")!="determined"):
        raise ValueError("Projected an unresolved policy")
    if history is not None and first["status"]!="insufficient":
        raise ValueError("Policy expanded its vocabulary without a counterexample")
    if first["status"]=="pending" and rejected=="pending" and refined is rewrite is None:
        return
    conflict=checked_view_conflict(rows,answers,first)
    if conflict:
        commands=[previous_command(public_response(public,events[e])) for e in train]
        if None in commands:
            if rejected=="unreadable_command" and history is refined is rewrite is None:
                return
            raise ValueError("A policy command is unreadable")
        if version>=2:
            selected=checked_command_cover(rows,answers,commands,history)
        else:
            selected=None if commands[conflict[0]]==commands[conflict[1]] else sorted(set(map(tuple,commands)))
        if selected is None:
            if rejected=="unseparated" and refined is rewrite is None:
                return
            raise ValueError("Command refinement failed to separate the original pair")
        for cmd in selected:
            defs.append(dict(kind="previous_command",value=list(cmd)))
            for row,value in zip(rows,commands,strict=True):
                row.append(tuple(value)==cmd)
        if refined["status"]=="pending" and rejected=="pending" and rewrite is None:
            return
        if checked_view_conflict(rows,answers,refined):
            if rejected=="insufficient" and rewrite is None:
                return
            raise ValueError("A refined policy still has an observed counterexample")
    elif refined is not None:
        raise ValueError("Policy expanded its vocabulary without a counterexample")
    if version>=3:
        from scripts.v21_policy_projection import checked_policy_projection
        grammar=checked_policy_projection(proof["projection"],rows,answers,defs,rec["operands"])
    if rejected in ("no_solution","synthesis_pending") and rewrite is None:
        return
    def reads(node):
        if set(node)=={"var"}:
            return {node["var"]}
        if set(node)!={"op","args"} or node["op"] not in ("and","or","not") or (
                len(node["args"])!=1 if node["op"]=="not" else len(node["args"])<2):
            raise ValueError("Policy escaped the Boolean synthesis grammar")
        return set().union(*(reads(a) for a in node["args"]))
    names=[f"atom_{i}" for i in range(1,len(defs)+1)]
    vocab=dict(zip(names,defs,strict=True))
    used=reads(layout["guard"])
    if version>=3 and not used<=grammar:
        raise ValueError("Guard used a deferred policy input")
    if layout["atoms"]!={k:vocab[k] for k in used}:
        raise ValueError("Published guard reads differ from the original policy vocabulary")
    wrong={i for i,(row,y) in enumerate(zip(rows,answers,strict=True),1)
           if logic(layout["guard"],dict(zip(names,row,strict=True))) is not y}
    if rewrite["status"]=="pending" and rejected=="pending":
        return
    if rewrite["status"]=="counterexample" and rejected=="counterexample" and rewrite["row"] in wrong:
        return
    if wrong or rewrite["status"]!="verified":
        raise ValueError("Guard rewrite differs on the frozen finite domain")
    outcomes=[]
    for op,y in zip(proof["held_out"],expected,strict=True):
        if history is not None:
            command=previous_command(public_response(public,events[op["event"]]))
            if command not in history["domain"]:
                outcomes.append("unreadable_command" if command is None else "unseen_command")
                continue
        value=policy_atom_reader(public,events,op)
        actual=logic(layout["guard"],{k:value(a) for k,a in layout["atoms"].items()})
        outcomes.append("unknown" if actual is None else "matched" if actual is y else "contradicted")
    status=("verified" if set(outcomes)=={"matched"} else
            "held_out_failed" if version<4 or "contradicted" in outcomes else "held_out_unreadable")
    if version==4 and proof["held_assessment"]!=dict(status=status,outcomes=outcomes):
        raise ValueError("Changed held-out branch assessment")
    if rejected!=(None if status=="verified" else status):
        raise ValueError("Unexplained held-out guard decision")


def count_guard_pattern(counts, positive, negative):
    """Reconstruct exact count closure and a necessity witness per selected column."""
    from scripts.v14_public_validation import minimal_distinction_cover

    if not positive or len(negative) < 2 or any(counts[i] is None for i in positive + negative):
        return None
    anchor = counts[positive[0]]
    intent = [j+1 for j, value in enumerate(anchor) if all(counts[i][j] == value for i in positive)]
    extent = [i+1 for i, row in enumerate(counts) if row is not None and all(row[j-1] == anchor[j-1] for j in intent)]
    known = set(extent)
    possible = [i+1 for i, row in enumerate(counts) if row is None or i+1 in known]
    clauses = [[j for j in intent if counts[i][j-1] != anchor[j-1]] for i in negative]
    cover = minimal_distinction_cover(clauses, [i+1 for i in negative])
    if len(cover["selected"]) < 2:
        return None
    return dict(version=1, anchor=anchor, concept=dict(intent=intent, extent=extent, possible=possible), cover=cover)


def role_cardinality_target(values, positive, negative):
    """Infer an equality from complete labelled roles. Unlabelled rows have no vote."""
    if not positive or not negative or any(values[i] is None for i in positive + negative):
        return None
    n = values[positive[0]]
    if all(values[i] == n for i in positive) and all(values[i] != n for i in negative):
        return n
    return None


def role_count_candidate(candidate):
    return ("role_cardinality" in candidate or "role_cardinality" in candidate["generators"]
            or "neighbor_count" in candidate and not {"pigment", "pigments"}.intersection(candidate))


def role_count_threshold(candidate):
    n = candidate.get("neighbor_count")
    generators = candidate["generators"]
    if (candidate.get("role_cardinality") is not True or "role_cardinality" not in generators
            or set(generators) - {"role_cardinality", "typed_construction_method"}
            or type(n) is not int or n < 0 or any(k in candidate for k in ("pigment", "pigments", "count_pattern"))
            or "relation" in candidate and candidate["relation"] != "domain_membership"):
        raise ValueError("Role cardinality needs an unfiltered nonnegative role count")
    return n


def measured_role_counts(subject, tables, connectivity, *, membership, cardinality):
    graph = ("member-" if membership else "adjacent-") + str(connectivity)
    roles = {r for source, r in tables[graph] if source == subject}
    colors = tables[f"color-{connectivity}"]
    if cardinality:
        # A composite neighbour can have many colour witnesses for one role.
        if roles.difference(r for r, _ in colors):
            raise ValueError("A counted role has no source colour evidence")
        return len(roles)
    counts = Counter(p for role, p in colors if role in roles)
    return [counts[p] for p in range(16)]


def count_pattern_expression(pattern, connectivity, *, count_subject, membership, role_count=None):
    def op(kind, *args, **layout):
        return [dict(kind=kind, layout=layout), *args]

    def atom(name):
        return op("Atom", 0, name=f"{name}-{connectivity}", phase="before")

    colors, edges = atom("color"), atom("member" if membership else "adjacent")
    scope = atom("count-domain") if count_subject else op("Project", colors, columns=[0])
    if count_subject and not membership:
        edges = op("Join", edges, scope, shared=[[0, 0]], output=[0, 1], distinct=[])

    def arm(selected, n):
        joined = op("Join", edges, selected, shared=[[1, 0]], output=[0, 1, 3], distinct=[])
        size = op("CountDistinct", joined, scope, groups=[0], distinct=[1])
        return op("Project", op("SelectEqual", size, left=1, value=n), columns=[0])

    if role_count is not None:
        return arm(colors, role_count)
    expected = None
    for j in pattern["cover"]["selected"]:
        clause = arm(op("SelectEqual", colors, left=1, value=j-1), pattern["anchor"][j-1])
        expected = clause if expected is None else op("Join", expected, clause, shared=[[0, 0]], output=[0], distinct=[])
    return expected


def checked_count_conjunction(public, packet, rec, candidate, events, relation_calls, cache):
    from tests.bench.v14_numeric_process import term_text
    from tests.bench.v16_relation_evidence import guard_registry, guard_operand_rows

    cert = packet["certificate"]
    domain = cert.get("count_domain")
    membership = candidate.get("relation") == "domain_membership"
    connectivity = rec["connectivity"]
    cardinality = role_count_candidate(candidate)
    if (membership and (domain is None or connectivity != 4) or candidate["path_length"] != 1
            or candidate["connectivity"] != connectivity or connectivity not in (4, 8)):
        raise ValueError("Count guard changed the role of its measured conditions")
    if cardinality:
        target = role_count_threshold(candidate)
        if ([b["port"] for b in rec["operands"]] != cert["precise_ports"]
                or any(b.get("count_domain") != domain for b in rec["operands"])
                or list(dict.fromkeys(b["event"] for b in rec["operands"])) != cert["recalled_events"]):
            raise ValueError("Role cardinality changed the source binding, scope or recalled interventions")
    elif "count_conjunction" not in candidate["generators"]:
        raise ValueError("Count conjunction changed its generator")
    ops, definitions = guard_registry(packet, candidate["entry"])
    root = candidate["entry"]["definition"]["body"]
    ref = candidate["entry"]["stable_id"]

    def read(before, binding):
        key = before, 4 if domain is not None else connectivity
        if key not in cache:
            frame = public_response(public, events[before])["frame"][-1]
            cache[key] = frame, components(frame, key[1] == 8)
        frame, groups = cache[key]
        subject, tables = component_relations(frame, groups, connectivity, binding, domain)
        if subject is None:
            return None, "unknown_truth"
        counts = measured_role_counts(subject, tables, connectivity, membership=membership, cardinality=cardinality)
        result = (subject,) in guard_operand_rows(root, [None], ops, definitions, tables)
        if cardinality and result != (counts == target):
            raise ValueError("Compiled guard differs from the distinct role count")
        return counts, "proven" if result else "disproven"

    positive, negative, counts = [], [], []
    for i, (comparison, binding) in enumerate(zip(cert["comparison"], rec["operands"], strict=True)):
        origin, before = comparison["event_ref"], comparison["before_ref"]
        if (origin != binding["event"] or before != binding["before"] or events[origin]["before_ref"] != before
                or events[origin]["completion"] != "confirmed" or events[before]["sequence"] >= events[origin]["sequence"]):
            raise ValueError("Count guard lost the measured role of its original comparisons")
        if cardinality and comparison["verdict"] == "unknown_truth":
            counts.append(None)
            continue
        row, verdict = read(before, binding)
        counts.append(row)
        if comparison["verdict"] == "unknown_truth":
            continue
        if comparison["verdict"] != verdict:
            raise ValueError("Count guard differs from a measured source")
        (positive if verdict == "proven" else negative).append(i)
    if cardinality:
        n = role_cardinality_target(counts, positive, negative)
        if n is None or n != target:
            raise ValueError("Role cardinality lacks complete separating positive and negative evidence")
        expected = count_pattern_expression(None, connectivity, count_subject=domain is not None,
                                            membership=membership, role_count=n)
        detail = dict(neighbor_count=n, membership=membership)
    else:
        pattern = count_guard_pattern(counts, positive, negative)
        if (pattern is None or digest(pattern) != digest(candidate["count_pattern"])
                or candidate["pigments"] != [j-1 for j in pattern["cover"]["selected"]]):
            raise ValueError("Count conjunction changed its closure, minimal columns or omission evidence")
        expected = count_pattern_expression(pattern, connectivity, count_subject=domain is not None, membership=membership)
        detail = dict(selected=pattern["cover"]["selected"])

    def expression(node):
        if node == dict(kind="Param", index=0):
            return 0
        return [ops[node["operator"]]["descriptor"], *map(expression, node["args"])]

    if digest(expression(root)) != digest(expected) or candidate["program"] != term_text(root, ["$0"]):
        raise ValueError("Count guard changed the compiled columns or grouping domain")
    uses = []
    for eid, query, binding in relation_calls.get(ref, ()):
        if binding.get("certificate") != packet["certificate_sha256"]:
            continue
        if any(events[r["event_ref"]]["sequence"] >= events[eid]["sequence"] for r in cert["comparison"]):
            raise ValueError("Count guard used a future observation")
        measured, verdict = read(events[eid]["before_ref"], binding)
        if verdict != binding["truth"]:
            raise ValueError("Count guard differs on the actual pre-action role")
        uses.append(dict(event=eid, query=query, truth=verdict, **({"measured": measured} if cardinality else {})))
    return dict(definition=ref, **detail, uses=uses)


def factor_evidence(public,events,used,relation_calls):
    views=[]
    cache={}
    for path in (public/"publication"/"constructed").glob("*.json"):
        blob=load(path)
        cert=blob.get("certificate",{})
        if any(role_count_candidate(c) and sum(v["connectivity"] == c["connectivity"]
                for v in cert.get("incidence_views", ())) != 1 for c in cert.get("candidates", ())):
            raise ValueError("Role cardinality needs a unique measured incidence view")
        if "incidence_views" not in cert:
            continue
        if digest(cert)!=path.stem or blob["certificate_sha256"]!=path.stem:
            raise ValueError("Incidence certificate differs from its content")
        check_guard_witness_closure(cert)
        if "role_recall" in cert:
            from tests.bench.v21_phase_rebinding import check_guard_phases
            check_guard_phases(cert, events, lru_cache(maxsize=32)(lambda ref: public_response(public, events[ref])))
        for rec in cert["incidence_views"]:
            view=rec["view"]
            truths=raw_factor_view(public,events,rec,cache)
            check_extent_inversion(rec, cert["comparison"],
                                   [c for c in cert["candidates"] if c["connectivity"] == rec["connectivity"]])
            witnessed, count_patterns, role_counts = [], [], []
            for candidate in cert["candidates"]:
                if candidate["connectivity"]!=rec["connectivity"]:
                    continue
                if role_count_candidate(candidate):
                    role_counts.append(checked_count_conjunction(public,blob,rec,candidate,events,relation_calls,cache))
                elif "count_pattern" in candidate or "count_conjunction" in candidate["generators"]:
                    count_patterns.append(checked_count_conjunction(public,blob,rec,candidate,events,relation_calls,cache))
                if "incidence_closure" not in candidate["generators"]:
                    continue
                definition=candidate["entry"]["stable_id"]
                intent=candidate["pigments"]
                if not any(x["intent"]==intent for x in view["concepts"]):
                    raise ValueError("A BMF candidate does not correspond to a real closed intent")
                for eid,query,arg in relation_calls.get(definition,()):
                    if arg.get("certificate")!=path.stem or arg["support"] is None:
                        continue
                    if not all(events[source]["sequence"]<events[eid]["sequence"] for source in cert["recalled_events"]):
                        raise ValueError("Factorized guard has future source evidence")
                    before=events[eid]["before_ref"]
                    key=before,4 if "count_domain" in arg else candidate["connectivity"]
                    if key not in cache:
                        frame=public_response(public,events[before])["frame"][-1]
                        cache[key]=frame,components(frame,key[1]==8)
                    frame,groups=cache[key]
                    cells=bound_incidence(frame,groups,candidate["connectivity"],arg)
                    truth="disproven" if any(cells[p]=="0" for p in intent) else "proven" if all(cells[p]=="1" for p in intent) else "unknown_truth"
                    if truth!=arg["truth"]:
                        raise ValueError("A frozen relation guard differs from the independent pre-action role")
                    if truth!="unknown_truth":
                        witnessed.append({"definition":definition,"event":eid,"query":query})
            combined = composed_guard_evidence(public,blob,rec,events,relation_calls,cache,components)
            views.append({"certificate":path.stem,"connectivity":rec["connectivity"],"truths":sorted(truths),
                "objects":len(view["objects"]),"rectangles":len(view["factors"]),"used":witnessed,
                **({"count_conjunctions": count_patterns} if count_patterns else {}),
                **({"role_cardinalities": role_counts} if role_counts else {}),
                **({"composed_guards":combined} if combined else {})})
    from tests.bench.v14_policy_evidence import activation_refs, guard_value
    sequence={e:r["sequence"] for e,r in events.items()}
    policies=activation_refs(public,sequence)
    for (publication,definition),rows in policies.items():
        for policy,episodes,identity in rows:
            def walk(tree):
                if not isinstance(tree,dict):
                    return
                layout=tree.get("layout") or {}
                if "incidence" in layout:
                    yield digest(tree),layout
                for child in tree.get("children",()):
                    yield from walk(child)
            for guard_ref,layout in walk(policy["body"]["tree"]):
                rec=layout["incidence"]
                grounds=raw_policy_view(public,events,rec)
                factors={frozenset(c["intent"]) for c in rec["view"]["concepts"]}
                closures={name for name,atom in layout["atoms"].items() if atom["kind"]=="all" and
                          frozenset(digest(a) for a in atom["members"]) in factors}
                used_in_guard=any('"' + name + '"' in json.dumps(layout["guard"]) for name in closures)
                seen=[]
                for eid,context,wanted in used.get((publication,definition,guard_ref),()):
                    if eid in policy["training"] or events[eid]["sequence"]<=events[policy["available_after"]]["sequence"]:
                        continue
                    verdict=guard_value(layout,public_response(public,events[context]),None)
                    if verdict is None:
                        continue
                    if verdict!=wanted:
                        raise ValueError("A consumed policy factor differs from the original guard evaluation")
                    if used_in_guard:
                        seen.append({"definition":definition,"event":eid,"guard":guard_ref})
                views.append({"certificate":identity,"owner":definition,"truths":sorted(grounds),
                    "objects":len(rec["view"]["rows"]),"rectangles":len(rec["view"]["factors"]),
                    "used":seen})
    return views


def valid_groups(rows,n):
    """Independently enumerate inclusion-minimal transversals of a finite clause set."""
    terms={frozenset()}
    for edges in rows:
        clause=frozenset(edges)
        if not clause:
            return set()
        expanded={g for g in terms if g & clause}
        expanded.update(g|{v} for g in terms if not g & clause for v in clause)
        minimal=set()
        for g in sorted(expanded,key=len):
            if not any(m<=g for m in minimal):
                minimal.add(g)
        terms=minimal
    return terms


def check_factored_guard_subsets(frontier, falsifiers):
    """Check the same minimal guards through their exact exclusion classes."""
    by_exclusions = defaultdict(list)
    for literal in range(1,len(frontier["literals"])+1):
        exclusions = tuple(i for i,row in enumerate(falsifiers) if literal in row)
        if exclusions:
            by_exclusions[exclusions].append(literal)
    factors = sorted(by_exclusions.values(),key=lambda row:row[0])
    if frontier["factors"] != factors:
        raise ValueError("Factored guard changed one of the original exclusion classes")
    clauses = [{i for i,members in enumerate(factors,1) if members[0] in row} for row in falsifiers]
    expected = valid_groups(clauses,len(factors))
    covers = {frozenset(c) for c in frontier["covers"]}
    if (covers != expected or len(covers) != len(frontier["covers"]) or
            any(len(c) != len(set(c)) for c in frontier["covers"])):
        raise ValueError("Factored guard omitted or duplicated a minimal conjunction")
    count = sum(math.prod(len(factors[i-1]) for i in cover) for cover in expected)
    if frontier["represented"] != str(count):
        raise ValueError("Factored guard changed the number of original condition definitions")
    return count


def check_guard_clause_family(frontier, falsifiers, negative_events):
    rows={frozenset(row) for row in falsifiers}
    clauses=sorted((sorted(row) for row in rows if not any(other<row for other in rows)),key=lambda row:(len(row),row))
    if frontier["negatives"]!=negative_events or frontier["clauses"]!=clauses:
        raise ValueError("Guard clauses changed the complete family of original minimal conditions")


def checked_guard_omissions(packet,candidate,omissions,receipt,*,cover=None,transfer=None,width=0):
    """Independently re-read each omitted role from the original predecessors."""
    from tests.bench.v16_relation_evidence import guard_registry, guard_operand_rows
    from tests.bench.v18_guard_repair import checked_repair_columns, condition_arms, private_omissions
    cert=packet["certificate"]
    ops,defs=guard_registry(packet,candidate["entry"])
    root=candidate["entry"]["definition"]["body"]
    if ops[root["operator"]]["descriptor"]!={"kind":"Join","layout":{"shared":[[0,0]],"output":[0],"distinct":[]}}:
        raise ValueError("A guard repair changed the role or phase of its join")
    domain=cert.get("count_domain")
    connectivity=candidate["connectivity"]
    view=next(v for v in cert["incidence_views"] if v["connectivity"]==connectivity)
    arms=condition_arms(root,width) if width else ()
    positive,negative=[],[]
    origins,parent,colors,pairs,conditions={},{},{},{},{}
    for index,(row,binding) in enumerate(zip(cert["comparison"],view["operands"],strict=True),1):
        if row["verdict"]!="disproven" and not (cover is not None and row["verdict"]=="proven"):
            continue
        (positive if row["verdict"]=="proven" else negative).append(index)
        origins[index]=row["event_ref"]
        event,_=receipt(row["event_ref"])
        prior,raw=receipt(row["before_ref"])
        if (binding["event"]!=row["event_ref"] or binding["before"]!=row["before_ref"]
                or event["completion"]!="confirmed" or event["before_ref"]!=binding["before"]
                or prior["sequence"]>=event["sequence"]):
            raise ValueError("A guard omission changed its original predecessor or role")
        frame=raw["frame"][-1]
        groups=components(frame,domain is None and connectivity==8)
        subject,tables=component_relations(frame,groups,connectivity,binding,domain)
        if subject is None:
            continue
        def answer(arg):
            return (subject,) in guard_operand_rows(arg,[None],ops,defs,tables)
        left,right=map(answer,root["args"])
        if cover is not None:
            neighbors={b for a,b in tables[f"adjacent-{connectivity}"] if a==subject}
            parent[index]=left
            colors[index]={pigment for role,pigment in tables[f"color-{connectivity}"] if role in neighbors}
        if row["verdict"]=="disproven":
            pairs[index]=[left,right]
            if width:
                conditions[index]=[left,*map(answer,arms[1:])]
    if digest(omissions)!=digest(private_omissions(pairs,2,origins)):
        raise ValueError("Dropping the guard arm did not restore its observed false positive")
    if cover is not None:
        checked_repair_columns(root,ops,connectivity,cover,positive,negative,parent,colors,origins)
    if width and digest(transfer["condition_omissions"])!=digest(private_omissions(conditions,width+1,origins)):
        raise ValueError("A transferred repair lost a private omission or counted a repeated witness")


def guard_reader(public,events,*,source=None):
    from scripts.v14_public_validation import (transition_condition_history,
        transition_condition_scene, transition_condition_truth)

    from tests.bench.v21_contrast_dimensions import episode_commands, ground_contrast

    source=source or public
    session = Path(source) / "learning/session.json" if source is not None else None
    isolated = session is not None and session.is_file() and load(session).get("endpoint_history_version") == 1
    @lru_cache(maxsize=160)
    def raw(eid):
        return public_response(source,events[eid])
    @lru_cache(maxsize=64)
    def actual_parts(eid):
        return components(raw(eid)["frame"][-1],False)
    @lru_cache(maxsize=64)
    def endpoint_scene(eid):
        return transition_condition_scene(raw(events[eid]["before_ref"])["frame"][-1],events[eid]["action"])

    def ground(atom,eid,operand=None,port=None):
        before=events[eid]["before_ref"]
        if before not in events:
            return None
        if isinstance(operand,dict) and "history_reads" in operand:
            if operand["before"]!=before or "atom" not in atom or "required" not in atom:
                raise ValueError("Support condition literal lost its original predecessor")
            syntax=atom["atom"]
            command=events[eid]["action"]["id"] if isolated else None
            history, receipt_history = [], []
            if syntax[0] == "public_action_suffix":
                history=transition_condition_history(before,len(syntax[1]),lambda ref:(events[ref],raw(ref)),
                    set(operand["history_reads"]),command=command)
            elif syntax[0] == "public_receipt_suffix":
                reads = operand.get("receipt_reads", [])
                if reads and reads != operand["history_reads"][-len(reads):]:
                    raise ValueError("Support condition changed the qualified receipt suffix")
                receipt_history=transition_condition_history(before,len(syntax[1]),lambda ref:(events[ref],raw(ref)),
                    set(reads),receipts=True,command=command)
            return transition_condition_truth([atom],raw(before)["frame"][-1],endpoint_scene(eid),history,receipt_history)
        if atom["kind"]=="competing_guards":
            branches=[[ground(q,eid,operand,port) for q in terms] for terms in atom["alternatives"]]
            votes=[False if False in values else True if all(x is True for x in values) else None for values in branches]
            return votes[0] if votes and all(x is votes[0] for x in votes) else None
        current=events[eid]["action"]["id"]
        if atom["kind"]=="previous_response_transient_color":
            if type(current) is not int or not 1 <= current <= 6 or not episode_commands(events,raw,before,1):
                return None
            frames=raw(before)["frame"]
            predecessor=events[before].get("before_ref")
            base=raw(predecessor)["frame"][-1] if predecessor in events else frames[0]
            mids=frames[:-1] if predecessor in events else frames[1:-1]
            if any(len(f)!=len(base) or any(len(a)!=len(b) for a,b in zip(f,base)) for f in frames):
                return None
            return any(c==atom["color"] and c!=base[y][x] and c!=frames[-1][y][x]
                       for f in mids for y,row in enumerate(f) for x,c in enumerate(row))
        if atom["kind"] == "contrast_dimension":
            return ground_contrast(atom, events, raw, before, operand, port, current=current)
        if atom["kind"]=="motion_role_boundary":
            index=port or operand["default"]
            support=operand["roles"][index-1]["support"] if index else None
            if not support or support[0][2] not in atom["witnessed_role_colors"]:
                return None
            frame=raw(before)["frame"][-1]
            x,y=min(p[0] for p in support),min(p[1] for p in support)
            readings={frame[y+dy][x+dx]==color if 0<=y+dy<len(frame) and 0<=x+dx<len(frame[y+dy]) else None
                      for (dx,dy),color in atom["offsets"]}
            return readings.pop() if len(readings)==1 else None
        if atom["kind"]=="effect_port":
            return ground(atom["predicate"],eid,operand,atom["port"])
        if atom["kind"] in ("relative_component_color","destination_entry_color"):
            if operand is None:
                return NotImplemented
            port=port or operand["default"]
            if not port or port>len(operand["roles"]):
                return None
            role=operand["roles"][port-1]
            support=role["support"]
            if not support:
                return None
            frame=raw(before)["frame"][-1]
            cells={(x,y) for x,y,c in support if 0<=y<len(frame) and 0<=x<len(frame[y]) and frame[y][x]==c}
            if len(cells)!=len(support):
                raise ValueError("Frozen guard role does not exist in the original public frame")
            if atom["kind"]=="relative_component_color":
                x=min(a for a,b in cells)+atom["offset"][0];y=min(b for a,b in cells)+atom["offset"][1]
                return ground({**atom,"kind":"component_color","position":[x,y]},eid)
            dx,dy=role["delta"]
            entering={(x+dx,y+dy) for x,y in cells}-cells
            if not entering or any(y<0 or y>=len(frame) or x<0 or x>=len(frame[y]) for x,y in entering):
                return None
            return all(frame[y][x]==atom["color"] for x,y in entering)
        if atom["kind"] in ("previous_public_action","public_action_suffix"):
            expected=atom["actions"] if "actions" in atom else [atom["id"]]
            if (type(current) is not int or not 1 <= current <= 6 or
                    any(type(i) is not int or not 1 <= i <= 6 for i in expected)):
                return None
            history=episode_commands(events,raw,before,len(expected))
            return None if history is None else history==expected
        if atom["kind"]=="component_color":
            at=tuple(atom["position"])
            owner,parts,_=actual_parts(before)
            if at not in owner:
                return None
            pigment,cells=parts[owner[at]]
            x,y=min(x for x,y in cells),min(y for x,y in cells)
            if at!=(x,y) or {(u-x,v-y) for u,v in cells}!=set(map(tuple,atom["offsets"])):
                return None
            return pigment==atom["color"]
        return NotImplemented
    return ground,raw,actual_parts,endpoint_scene


def checked_guard_input_information(inputs,events,raw_outputs,read):
    report=inputs.get("input_information")
    if report is None:
        return True
    if (report["measure"],report["target"],report["unit"])!=(
            "uniform_over_confirmed_interventions","joint_effect_outcome","nats"):
        raise ValueError("Guard information uses a different empirical measure")
    positive,negative=set(inputs["positive"]),set(inputs["negative"])
    facts=report["facts"]
    complete=True
    for i,(eid,fact) in enumerate(zip(inputs["events"],facts,strict=True),1):
        row=events[eid]
        action=row["action"]
        expected=True if i in positive else False if i in negative else None
        if (fact["event"],fact["before"],fact["action"],fact["output"])!=(
                eid,row["before_ref"],[action["id"],action.get("x",-1),action.get("y",-1)],expected):
            raise ValueError("Guard information changed an intervention, action or observed outcome")
        if expected is not None:
            complete &= i in raw_outputs
            if i in raw_outputs and raw_outputs[i] != expected:
                raise ValueError("Guard information contradicts the original observed effect")

    def entropy(groups):
        counts=defaultdict(lambda: [0,0])
        for fact,key in zip(facts,groups,strict=True):
            counts[key][int(fact["output"])]+=1
        return -math.fsum(n/len(facts)*math.log(n/sum(c)) for c in counts.values() for n in c if n)

    for j,(atom,entry) in enumerate(zip(inputs["atoms"],report["entries"],strict=True),1):
        if entry["position"]!=j:
            raise ValueError("Guard information was attached to a different literal")
        readings=[read(atom,i) for i in range(len(facts))]
        if any(t is NotImplemented for t in readings):
            complete=False
            continue
        missing=[f["event"] for f,t in zip(facts,readings,strict=True) if f["output"] is None or t is None]
        if missing:
            if (entry["status"],entry["missing"],entry["recovered"])!=("unread",missing,None):
                raise ValueError("Guard information discarded an unread observation")
            continue
        if entry["status"]=="condition_outside_fine_input" and entry["recovered"] is None:
            complete=False
            continue
        action_groups=[tuple(f["action"]) for f in facts]
        recovered=max(0.,entropy(action_groups)-entropy(list(zip(action_groups,readings,strict=True))))
        if (entry["status"]!="measured" or entry["missing"] or
                not isinstance(entry["recovered"],(int,float)) or not math.isclose(entry["recovered"],recovered,abs_tol=1e-10)):
            raise ValueError("Guard information differs from the same empirical outcomes and fixed action domain")
    return complete


def guard_evidence(public,events,*,source=None):
    from scripts.v14_public_validation import read_open_effect_value, transition_condition_effect

    ground,raw,actual_parts,endpoint_scene=guard_reader(public,events,source=source)
    certs=[]
    for path in (public/"learning"/"guard-proofs").glob("*/input.json"):
        inputs=load(path)
        if isinstance(inputs.get("query_scope"),dict) and inputs["query_scope"].get("kind")=="program_interface_condition":
            continue  # The program closure audit reads these interface predicates and their original scopes.
        ids=inputs["events"]
        if any(i not in events for i in ids) or len(ids)!=len(set(ids)):
            continue
        literals=inputs["literals"]
        if [json.loads(k) for k in literals]!=inputs["atoms"]:
            raise ValueError("Guard candidate changed its identity")
        rows=inputs["false_literals"]
        if len(rows)!=len(inputs["negative"]) or any(i<1 or i>len(literals) for c in rows for i in c):
            raise ValueError("Guard counterexample lies outside the declared finite scope")
        independent=bool(literals)
        atoms=inputs["atoms"]
        roles=inputs.get("operands") or [None]*len(ids)
        raw_outputs={}
        open_reads={}
        query=inputs.get("query_scope")
        endpoint_condition=isinstance(query,dict) and query.get("kind")=="transition_support_domain"
        if endpoint_condition:
            phase=query["effect"]["phase"]
            window="final" if not phase else "indexed"
            if (query["phase"]!=phase-1 or query["window"]!=window or inputs["positive"]!=[1] or query["anchor"]!=ids[0]
                    or query["effect"]["key"]!=query["definition"]):
                raise ValueError("Support condition frontier changed its frozen effect scope")
        for i,eid in enumerate(ids):
            role=roles[i]
            if endpoint_condition:
                row=events[eid]
                before=row["before_ref"]
                if before not in events or role["before"]!=before:
                    raise ValueError("Support condition frontier changed its public receipt")
                measured=transition_condition_effect(query["effect"],row,raw(before),raw(eid),endpoint_scene(eid))
                if measured is not None:
                    raw_outputs[i+1]=measured
            elif isinstance(query,dict) and query.get("kind")=="public_pixel_changed":
                x,y=query["x"],query["y"]
                if events[eid]["action"]!=query["action"]:
                    raise ValueError("Declared counterexample belongs to a different action")
                raw_outputs[i+1]=raw(eid)["frame"][-1][y][x]!=raw(events[eid]["before_ref"])["frame"][-1][y][x]
            elif isinstance(role,dict) and role["before"]==events[eid]["before_ref"]:
                if not raw(eid)["frame"]:
                    raise ValueError("Missing original frame for a guard output")
                values=[]
                for port in role["roles"]:
                    support=port["support"]
                    if port["family"] not in ("translation","pigment") or not support:
                        values.append(None)
                        continue
                    before=raw(role["before"])["frame"][-1]
                    if any(before[y][x]!=c for x,y,c in support):
                        raise ValueError("Guard source support differs from original frame")
                    owner,parts,_=actual_parts(eid)
                    old=set(map(tuple,support))
                    ox=min(x for x,y,c in old);oy=min(y for x,y,c in old)
                    offsets={(x-ox,y-oy) for x,y,c in old}
                    open_value=None
                    if "open_output" in port:
                        try:
                            open_value=read_open_effect_value(port["open_output"],support,before,
                                open_reads.setdefault(role["before"],{}))
                        except ValueError:
                            values.append(None)
                            continue
                    if port["family"]=="pigment":
                        candidates=[pigment for pigment,cells in parts if cells=={(x,y) for x,y,c in old}]
                        predicted=port["values"][-1] if open_value is None else open_value
                        values.append(candidates[0]==predicted if len(candidates)==1 else None)
                        continue
                    dx,dy=port["delta"]
                    if open_value is not None and open_value!=[dx,dy]:
                        raise ValueError("Guard displacement differs from the original open relation")
                    color={c for x,y,c in old}
                    moved={(x+dx,y+dy) for x,y,c in old}
                    if len(color)!=1 or not all((x,y) in owner for x,y in moved):
                        values.append(None)
                        continue
                    # A unique matched full region in both pre- and post-state has a measurable displacement.
                    def anchors(regions):
                        result=[]
                        for pigment,cells in regions:
                            if pigment not in color or len(cells)!=len(offsets):
                                continue
                            u,v=min(x for x,y in cells),min(y for x,y in cells)
                            if {(x-u,y-v) for x,y in cells}==offsets:
                                result.append((u,v))
                        return result
                    pre=anchors(actual_parts(role["before"])[1])
                    post=anchors(parts)
                    if pre==[(ox,oy)] and len(post)==1:
                        values.append(post[0]==(ox+dx,oy+dy))
                    else:
                        values.append(None)
                if any(v is False for v in values):
                    raw_outputs[i+1]=False
                elif values and all(v is True for v in values):
                    raw_outputs[i+1]=True
        if any(raw_outputs[i]!=truth for indices,truth in ((inputs["positive"],True),(inputs["negative"],False)) for i in indices if i in raw_outputs):
            raise ValueError("A training outcome differs from an independently observable raw query")
        independent &= all(i in raw_outputs for i in inputs["positive"]+inputs["negative"])
        for i in inputs["positive"]:
            values=[ground(a,ids[i-1],roles[i-1]) for a in atoms]
            if any(v is False for v in values):
                raise ValueError("Raw public precondition contradicts a declared true literal")
            independent &= all(v is True for v in values)
        for i,clause in zip(inputs["negative"],rows,strict=True):
            for j,atom in enumerate(atoms,1):
                truth=ground(atom,ids[i-1],roles[i-1])
                if truth is NotImplemented or (truth is None and not endpoint_condition):
                    independent=False
                elif (truth is False)!=(j in clause):
                    raise ValueError("Independent public predicate differs from the exclusion certificate")
        independent &= checked_guard_input_information(inputs,events,raw_outputs,lambda atom,i:ground(atom,ids[i],roles[i]))
        solutions=valid_groups(rows,len(literals))
        for result in path.parent.glob("*.json"):
            if result==path:
                continue
            data=load(result)
            if data["scope"]!=path.parent.name or digest(data)!=result.stem:
                raise ValueError("Guard exclusion record changed")
            observed=set(map(frozenset,data["solutions"]))
            if not observed<=solutions or (data["complete"] and data["max_atoms"] is None and observed!=solutions):
                raise ValueError("Retained guards differ from independent finite enumeration")
            if data["complete"] and (data["pending"] or data["deferred"]):
                raise ValueError("Undischarged deterministic search advertised exhaustion")
            old_available=True
            for p in data["pruning"]:
                group,reason=map(frozenset,(p["group"],p["reason"]))
                if p["kind"]=="has_adequate_subset":
                    valid=reason in solutions and reason<=group
                elif p["kind"]=="no_known_excluding_literal":
                    valid=any(i in reason and not c for i,c in zip(inputs["negative"],rows,strict=True))
                else:
                    parent=path.parent.parent/str(data["parent"])/"input.json"
                    old=load(parent) if parent.is_file() else None
                    valid=p["kind"]=="revalidated_minimal" and group in solutions and data["parent"] is not None
                    old_available &= old is not None
                    if old is not None:
                        valid &= reason in valid_groups(old["false_literals"],len(old["literals"])) and {old["literals"][j-1] for j in reason}=={literals[j-1] for j in group}
                if not valid:
                    raise ValueError("A pruned hypothesis has no scoped certificate")
            record={"scope":data["scope"],"parent":data["parent"],"complete":data["complete"],
                "raw_checked":independent and old_available,"dispositions":sorted({r["kind"] for r in data["pruning"]}),"events":ids}
            certs.append(record)
    return certs


def wire_key(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"))


def mapping(pairs):
    return {wire_key(x["key"]):x["value"] for x in pairs}


def state_policy(context, artifact):
    """Replay a lifted or concrete branching policy against the same original finite transition."""
    if not artifact or not artifact.get("policy"):
        return False
    states=set(map(wire_key,context["states"]))
    goal=set(map(wire_key,context["goal"]))
    enabled={k:set(map(wire_key,v)) for k,v in mapping(context["enabled"]).items()}
    observations=mapping(context["observations"])
    versions=mapping(context["versions"])
    scope={(wire_key(r["state"]),wire_key(r["action"])):r["scope"] for r in context["transitions"]}
    def replay(node,belief):
        if not belief or not belief<=states or not belief<=set(map(wire_key,node["belief"])):
            return False
        if any(versions.get(k)!=v for k,v in mapping(node["dependencies"]).items()):
            return False
        if node["action"] is None:
            return belief<=goal
        action=wire_key(node["action"])
        children=mapping(node["branches"])
        successors=defaultdict(set)
        for state in belief:
            edge=scope.get((state,action))
            if action not in enabled.get(state,()) or not edge or edge["domain"]!="proven" or not edge["complete"] or edge["failed"] or not edge["states"]:
                return False
            for target in map(wire_key,edge["states"]):
                labels=observations.get(target,())
                if not labels:
                    return False
                for label in map(wire_key,labels):
                    successors[label].add(target)
        return all(label in children and replay(children[label],child) for label,child in successors.items())
    return replay(artifact["policy"],set(map(wire_key,context["belief"])))


def stochastic_pruning(public,events):
    """An admitted random outcome changes weight; only excluded support removes a member in this scope."""
    from tests.bench import v14_computation_process as pc
    if not (public/"learning"/"circuit-jobs").is_dir():
        return []
    ledger,blob=pc.authenticated(public)
    values=lru_cache(maxsize=128)(lambda eid:pc.class_cells(public,ledger,eid))
    cache,past,results={},{},[]
    for eid,(event,_) in ledger.items():
        if not event["action"]["id"]:
            continue
        dec,check,_,_=values(eid)
        p,feedback=dec.get("circuit_prediction"),check.get("circuit_prediction_feedback")
        if not p or not feedback or not set(blob(p["model_ref"])["job"]["construction_events"])<=events.keys():
            continue
        verified=pc.circuit_observation(public,ledger,blob,eid,p,feedback,values,cache)
        if not verified["live"] or p["random"]:
            continue
        model=blob(p["model_ref"])
        scope=(p["model_ref"],p["scope"],p["stratum"])
        history=past.setdefault(scope,{})
        loss={r["identity"]:math.log(r["prior"]) for r in model["job"]["structures"] if model["members"].get(r["identity"],{}).get("status")=="fitted"}
        excluded=set()
        if any(r not in history for r in p["weight_events"]):
            continue
        evidence=[history[r] for r in p["weight_events"]]
        for r in evidence:
            for mid,status in r.items():
                if status["fate"]=="structural_conflict":
                    excluded.add(mid)
                elif status["fate"]=="scored":
                    loss[mid]+=status["logp"]
        survivors=set(loss)-excluded
        peak=max((loss[m] for m in survivors),default=0)
        norm=sum(math.exp(loss[m]-peak) for m in survivors)
        new={}
        positions=list(product(*(t["domain"] for t in p["targets"])))
        for member,outcome in zip(p["members"],feedback["members"],strict=True):
            mid=member["id"]
            log_weight=loss[mid]-peak-math.log(norm) if mid in survivors else None
            weight=math.exp(log_weight) if log_weight is not None else 0
            if member.get("weight_status")=="numeric_unknown":
                if (member["weight"] is not None or log_weight is None or weight!=0 or
                        not pc.close(member["log_weight"],log_weight)):
                    raise ValueError("A numerically unresolved member was confused with a scoped exclusion")
            elif member["weight"] is None or not pc.close(weight,member["weight"]) or (member["weight"]==0 and mid in survivors):
                raise ValueError("Recomputed public member weight or exclusion differs")
            if "log_weight" in member and log_weight is None and member["log_weight"] is not None:
                raise ValueError("Excluded member retained a different logarithmic qualification")
            for oldid,r in zip(p["weight_events"],evidence,strict=True):
                if mid in r and r[mid]["multi"] and r[mid]["fate"]=="scored" and weight>0:
                    results.append({"previous":oldid,"event":eid,"member":mid,"status":"stochastic_survived"})
                if mid in r and r[mid]["fate"]=="structural_conflict" and mid in excluded and weight==0:
                    results.append({"previous":oldid,"event":eid,"member":mid,"status":"scoped_exclusion"})
            f=member["forecast"]
            if f["status"]!="supported":
                continue
            match=[i for i,r in enumerate(positions) if all(a is None or a==v for a,v in zip(feedback["actual"],r,strict=True))]
            admitted=any(f["structural_support"][i] for i in match)
            if outcome["status"]=="structural_conflict" and (admitted or all(a is None for a in feedback["actual"])):
                raise ValueError("Unresolved or supported public outcome pruned a random member")
            new[mid]={"fate":outcome["status"],"logp":outcome["log_probability"],
                      "multi":sum(v>0 for v in f["probabilities"])>1}
        history[eid]=new
    return results


def exact_join_key(row):
    return tuple(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":")) for v in row)


def verify_join_pair_material(left, right, pairs):
    left_keys,right_keys=list(map(exact_join_key,left)),list(map(exact_join_key,right))
    left_counts,right_counts=Counter(left_keys),Counter(right_keys)
    expected=sum(n*right_counts[key] for key,n in left_counts.items())
    if len(pairs)!=expected:
        raise ValueError("Exact join omitted or added a duplicate-key pairing")
    seen=set()
    for pair in pairs:
        if (len(pair)!=2 or any(type(n) is not int for n in pair) or not 1<=pair[0]<=len(left_keys)
                or not 1<=pair[1]<=len(right_keys) or left_keys[pair[0]-1]!=right_keys[pair[1]-1]
                or tuple(pair) in seen):
            raise ValueError("Exact join returned an invalid or duplicate original row pair")
        seen.add(tuple(pair))
    return seen, {side:dict(distinct=len(counts),maximum=max(counts.values(),default=0))
                  for side,counts in (("left",left_counts),("right",right_counts))}


def exact_join_routes(left, right, version):
    if version not in ("exact-row-pairs/v1", "exact-row-pairs/v2", "exact-row-pairs/v3"):
        raise ValueError("Unknown physical join contract")
    if not left or not right:
        return "empty_input", None
    if version != "exact-row-pairs/v1":
        if left * right <= 4096:
            return "index", "scan"
        return ("left_index" if version == "exact-row-pairs/v3" else "galley"), "index"
    return ("index", "galley") if max(left, right) <= 32 else ("galley", "index")


def checked_join_compression(row, context, direct, alternate):
    left,right=context["left_keys"],context["right_keys"]
    if (not left or not right or context["consumer"]!=row["consumer"]
            or any(len(k)!=len(context["types"]["left"]) for k in left)
            or any(len(k)!=len(context["types"]["right"]) for k in right)
            or context["version"] != "exact-row-pairs/v1" and "schedule" not in context
            or context.get("request_context", {}).get("pair_version") !=
            (context["version"] if context["version"] == "exact-row-pairs/v3" else None)
            or (context["direct"], context["alternative"]) != exact_join_routes(len(left),len(right),context["version"])):
        raise ValueError("Join comparison changed its frozen key layout or physical routes")
    if "schedule" in context and (context["schedule"]!="default" or not context.get("galley") or
            row["scope"]!=digest([context["consumer"],context["version"],context["galley"],
                                   context["schedule"],context["types"],context["layout"]])):
        raise ValueError("Join comparison changed its physical scheduler identity")
    left_digest,right_digest=digest(left),digest(right)
    identity=digest(dict(left=left_digest,right=right_digest,scope=row["scope"]))
    if (identity!=context["identity"] or sorted({identity,left_digest,right_digest})!=row["reads"] or
            digest(row["reads"])!=row['dependency']):
        raise ValueError("Exact join comparison changed its ordered key dependency")
    first,frequency=verify_join_pair_material(left,right,direct)
    second,_=verify_join_pair_material(left,right,alternate)
    if direct!=sorted(direct) or alternate!=sorted(alternate) or context.get("frequency")!=frequency or context["frequency_ns"]<0:
        raise ValueError("Exact join certificate lost canonical pairs or the measured frequency census")
    return first==second


def check_join_backend(workload, backend, lane, expected_version=None):
    version = workload.get("pair_version")
    if backend in ("result_cache", "resumable-index"):
        if version is not None:
            raise ValueError("A resumable plan used the exact pair contract")
        return
    if expected_version is not None and (version == "exact-row-pairs/v3") != (expected_version == 3):
        raise ValueError("Exact pair account used another session protocol")
    if version is None:
        if backend == "left_index":
            raise ValueError("Earlier contracts cannot use left postings")
        return
    if version != "exact-row-pairs/v3" or "schedule" not in workload:
        raise ValueError("Unknown indexed join version or scheduler")
    direct, alternate = exact_join_routes(workload["left"], workload["right"], version)
    if backend == "failed" and lane == "request":
        return
    if (lane not in ("paired_direct", "paired_alternative", "ordinary", "request", "outer_trial")
            or backend not in (direct, alternate)
            or lane == "paired_alternative" and backend != alternate
            or (lane in ("paired_direct", "outer_trial") or workload.get("first")) and backend != direct):
        raise ValueError("Indexed join used a different trial direction")


def checked_join_account(snapshot, decisions, operation_deliveries, expected_version=None):
    if not isinstance(snapshot.get("generation"),str) or not all(snapshot.get(k) for k in ("host","cpu","julia","galley")):
        raise ValueError("Physical join ledger omitted the executing native build")
    cases=set()
    totals=Counter()
    paired=Counter()
    lanes=defaultdict(Counter)
    for row in snapshot["rows"]:
        workload,backend,lane,counts=(row[k] for k in ("workload","backend","lane","counts"))
        identity=json.dumps([workload,backend,lane],sort_keys=True)
        if identity in cases or any(type(v)!=int or v<0 for v in counts.values()):
            raise ValueError("Physical join counts are duplicated or unsigned")
        cases.add(identity)
        check_join_backend(workload, backend, lane, expected_version)
        if (backend not in ("empty_input","index","left_index","galley","scan","resumable-index","result_cache","failed")
                or backend == "scan" and (not 0 < workload["left"] * workload["right"] <= 4096
                                         or lane not in ("paired_alternative", "request", "ordinary"))
                or min(workload["left"],workload["right"],workload["columns"])<0
                or counts["lock_wait_ns"]>counts["wall_ns"] or counts["verified_reuses"]>counts["deliveries"]
                or counts["exclusive_ns"]+counts["nested_ns"]+counts["bridge_ns"]>counts["wall_ns"]
                or counts["cache_hits"] and (backend!="result_cache" or counts["attempts"])
                or counts["repeated"]>counts["requests"]):
            raise ValueError("Physical join charge mixed work, cache reuse or an unavailable route")
        if "schedule" in workload and workload["schedule"]!=("default" if workload["consumer"]=="exact-relation-join" else "adaptive"):
            raise ValueError("Physical join charge used another consumer's scheduler")
        if lane=="request" and (counts["attempts"] or counts["requests"]!=counts["deliveries"]+counts["failures"]):
            raise ValueError("A physical trial was charged as an ordinary delivery")
        if lane.startswith("paired_"):
            if counts["deliveries"] or counts["requests"]:
                raise ValueError("Paired physical attempts were published as ordinary connections")
            paired[lane]+=counts["attempts"]
        if lane.startswith("outer_trial") and (counts["requests"] or counts["deliveries"]):
            raise ValueError("A nested physical attempt was counted as an independent request")
        totals.update(counts)
        lanes[lane].update(counts)
    trials=sum(r["paired_trials"] for r in decisions if r["consumer"]=="exact-relation-join")
    if (snapshot["requests"]!=totals["requests"] or snapshot["distinct_exact_requests"]>totals["requests"]
            or trials>min(paired["paired_direct"],paired["paired_alternative"])):
        raise ValueError("Physical join ledger omitted a request or its comparison attempts")
    if len({r["id"] for r in snapshot["open"]})!=len(snapshot["open"]) or any(r["status"]!="open" for r in snapshot["open"]):
        raise ValueError("Resumable joins repeated a checkpoint or completion")
    samples=snapshot["delivered"]
    expected={k:v for k,v in operation_deliveries.items() if k.startswith(snapshot["generation"]+"/")}
    if ({r["request"]:r for r in samples}!=expected or len(samples)!=len(expected) or len(samples)>totals["deliveries"]
            or any(not 1<=int(r["request"].rsplit("/",1)[-1])<=snapshot["requests"] for r in samples)):
        raise ValueError("Physical join deliveries do not match the ordinary consumers' operation receipts")
    suggestions={s["id"] for s in snapshot["suggestions"]}
    if len(suggestions)!=len(snapshot["suggestions"]) or any(s not in suggestions for s,_ in snapshot["routed"]):
        raise ValueError("A physical factor lost its original construction suggestion")
    count_fields=("requests","deliveries","attempts","failures","repeated","verified_reuses","fragments","cache_hits","invalidations")
    return dict(generation=snapshot["generation"],totals={k:totals[k] for k in count_fields},
                by_stage={k:dict(v) for k,v in lanes.items()},completed_comparisons=trials,
                stages=dict(paired),incomplete=len(snapshot["open"]),suggestions=snapshot["suggestions"],
                routed=snapshot["routed"],scope_deliveries=samples)


def join_proof_operand(public, record):
    base=public/"blobs" if record["storage"]=="blobs" else public/"learning"/"compression-operands"
    raw=(base/record["sha256"]).read_bytes()
    if len(raw)!=record["bytes"] or sha256(raw).hexdigest()!=record["sha256"]:
        raise ValueError("An exact join reader lost its original physical certificate")
    return json.loads(raw)


def checked_join_factor_suggestions(public, snapshot, decisions):
    def layout_fields(rows):
        if isinstance(rows,dict):
            return rows
        fields={row["key"]:row["value"] for row in rows}
        if len(fields)!=len(rows):
            raise ValueError("A physical key layout repeated a field")
        return fields

    def normalize_column(column):
        if "path" not in column:
            return column
        return dict(column,path=[dict(step,layout=layout_fields(step["layout"])) for step in column["path"]])

    verified=[]
    exact={(r["scope"],tuple(r["reads"])):r for r in decisions if r["consumer"]=="exact-relation-join"}
    for suggestion in snapshot["suggestions"]:
        proof=suggestion.get("proof")
        if proof is None:
            continue
        operands=proof["operands"]
        context=join_proof_operand(public,operands["context"])
        ordered_reads={digest(context["left_keys"]),digest(context["right_keys"]),context["identity"]}
        decision=exact.get((proof["scope"],tuple(sorted(ordered_reads))))
        source=context["request_context"]
        column=suggestion["column"]
        if "path" in column:
            side=column["side"]-1
            slot=column["input_column"]
            if side not in (0,1) or not any(k[side]==slot for k in layout_fields(context["layout"])["shared"]):
                raise ValueError("A physical suggestion is outside its actual equality keys")
            for mapping in column["path"]:
                op=mapping["operation"]
                values=layout_fields(mapping["layout"]).get("columns",())
                if (slot!=mapping["output_column"] or op not in ("Project","Rename","SelectEqual")
                        or op!="SelectEqual" and not 0<=slot<len(values)):
                    raise ValueError("A physical suggestion changed its typed key lineage")
                slot=slot if op=="SelectEqual" else values[slot]
                if slot!=mapping["source_column"]:
                    raise ValueError("A physical suggestion used a different projected column")
            if slot!=column["column"]:
                raise ValueError("A physical suggestion changed its original before definition")
        request=f'{snapshot["generation"]}/'
        if (decision is None or context["request"]!=suggestion["request"] or context["identity"]!=suggestion["identity"]
                or not context["request"].startswith(request) or not 1<=int(context["request"][len(request):])<=snapshot["requests"]
                or any(suggestion[k]!=source[k] for k in ("before","cutoff","definitions","reads"))
                or normalize_column(column) not in [normalize_column(c) for c in source["attribute_columns"]]
                or column["sort"] not in ("Integer","Color")
                or column["phase"] not in ("before","timeless") or not suggestion["definitions"]
                or max(f["maximum"] for f in context["frequency"].values())<2
                or suggestion["id"]!=digest([column,suggestion["definitions"],suggestion["identity"],
                                              suggestion["before"],suggestion["library"]])
                or not checked_join_compression(decision,context,join_proof_operand(public,operands["direct"]),
                                                join_proof_operand(public,operands["alternative"]))):
            raise ValueError("A physical suggestion replaced its typed before column or duplicate-key certificate")
        verified.append(suggestion["id"])
    return sorted(verified)


def checked_join_window_feedback(public,snapshot,decisions,deliveries):
    rows=snapshot.get("window_feedback",())
    exact={(r["scope"],r["dependency"]):r for r in decisions if r["consumer"]=="exact-relation-join"}
    observed=set()
    used_requests=set()
    results=[]
    for result in rows:
        decision=exact.get((result["scope"],result["dependency"]))
        request=result["request"]
        ordinal=int(request.rsplit("/",1)[-1])
        identity=digest(["exact-join-window-review",result["generation"],result["scope"],
                         result["dependency"],result["certificate"]])
        issued_after=result.get("issued_after",0)
        if (decision is None or result["id"]!=identity or result["id"] in observed or request in used_requests
                or result["generation"]!=snapshot["generation"]
                or request.rsplit("/",1)[0]!=snapshot["generation"] or not 0<=issued_after<ordinal<=snapshot["requests"]
                or result["status"] not in ("superseded","execution_failed","one_certified_route")):
            raise ValueError("Window feedback replaced its original exact join request")
        observed.add(result["id"])
        used_requests.add(request)
        checked=False
        if result["status"]!="superseded":
            operands=result["operands"]
            context=join_proof_operand(public,operands["context"])
            prior=context["request"]
            use=result["observed_use"]
            direct=join_proof_operand(public,operands["direct"])
            if (result["certificate"]!=operands["context"]["sha256"] or result["paired_trials"]<2
                    or use!=result["next_paired_use"] or use<4 or use & (use-1)
                    or prior.rsplit("/",1)[0]!=snapshot["generation"] or int(prior.rsplit("/",1)[-1])>=ordinal
                    or "issued_after" in result and int(prior.rsplit("/",1)[-1])>issued_after
                    or not checked_join_compression(decision,context,direct,join_proof_operand(public,operands["alternative"]))):
                raise ValueError("A skipped recheck used a stale or inequivalent exact join certificate")
            if result["status"]=="one_certified_route":
                expected=context["alternative"] if result["alternate"] else context["direct"]
                delivery=deliveries.get(request)
                if (result["route"]!=expected or result["execution_ns"]<0 or delivery is not None and (
                        delivery["backend"]!=expected or delivery["pairs"]!=len(direct)
                        or delivery["consumer"]!="exact-relation-join"
                        or "issued_after" in result and delivery.get("window_review")!=result["id"])):
                    raise ValueError("A diagnostic choice changed its actual ordinary join route")
                checked=delivery is not None
        results.append(dict(result,ordinary_delivery_verified=checked))
    return results


def checked_three_join_deliveries(public, row, generation, deliveries):
    """Verify the ordered output commitments, including binary wins and remeasurements."""
    if not deliveries or sorted(deliveries) != list(range(1, row["uses"]+1)):
        raise ValueError("Three-input decision omitted or repeated a delivery")
    indexed = row.get("consumer") == "three-relation-join/v3"
    version = "exact-row-triples/v3" if indexed else "exact-row-triples/v2"
    accelerated = "indexed_paths" if indexed else "galley"
    root = digest([version, generation, row["scope"], row["dependency"]])
    arms = Counter()
    paired = 0
    last_operands = None
    refuted = False
    for ordinal in range(1, row["uses"]+1):
        operation, backend, delivery = deliveries[ordinal]
        if backend not in ("binary", accelerated):
            raise ValueError("Three-input backend does not match its derivation version")
        root = digest([root, operation])
        arms[backend] += 1
        if delivery["paired"] != (not refuted and ordinal & (ordinal-1) == 0):
            raise ValueError("Incorrect three-input measurement schedule")
        if delivery["paired"]:
            paired += 1
            last_operands = delivery["operands"]
            direct, alternate = (join_proof_operand(public, last_operands[k]) for k in ("direct","alternative"))
            if digest(direct) != delivery["output"]:
                raise ValueError("Three-input delivery does not match its original binary evaluation")
            refuted = direct != alternate
        if refuted and backend != "binary":
            raise ValueError("A refuted contraction was delivered")
    if (root != row["delivery_root"] or paired != row["paired_trials"] or last_operands != row["operands"]
            or (row["status"] == "refuted") != refuted or (row["status"] == "materialized") != (backend == accelerated)
            or arms["binary"] != row["account"]["direct_served"]
            or arms[accelerated] != row["account"]["alternative_served"]):
        raise ValueError("Three-input physical decisions disagree with delivered operations")


def compressions(public):
    outcomes=defaultdict(list)
    base=public/"learning"
    session = load(base / "session.json") if (base / "session.json").is_file() else {}
    expected_version = session.get("join_pair_version", 0) if session else None
    if session and (type(expected_version) is not int or expected_version not in (0, 3)):
        raise ValueError("Unsupported join session protocol")

    def bind_pair_version(version):
        if expected_version is not None and (version == "exact-row-pairs/v3") != (expected_version == 3):
            raise ValueError("Join operation does not belong to the active session protocol")

    deliveries={}
    fragments=Counter()
    confirmed=Counter()
    ordered_fragments=defaultdict(dict)
    for operation in (base/"operations").glob("*.json"):
        evidence=load(operation)
        if evidence.get("family")=="relations" and evidence.get("operation")=="JoinFragment" and "body" in evidence:
            from tests.bench.v14_program_process import checked_three_join
            if sha256(operation.read_bytes()).hexdigest()!=operation.stem:
                raise ValueError("Three-input join delivery lost its content address")
            checked_three_join(evidence["body"],evidence["cutoff"])
            f=evidence["body"]["fragment"]
            bind_pair_version(f.get("pair_version"))
            plan=(f["generation"],f["scope"],digest(f["dependencies"]))
            if f["version"] in ("exact-row-triples/v2", "exact-row-triples/v3"):
                delivery=f["delivery"]
                ordinal=delivery["ordinal"]
                if ordinal in ordered_fragments[plan]:
                    raise ValueError("Three-input delivery was published twice")
                ordered_fragments[plan][ordinal]=(operation.stem,evidence["body"]["backend"],delivery)
            else:
                fragments[plan]+=1
            continue
        if evidence.get("family")!="relations" or evidence.get("operation")!="Join" or "body" not in evidence:
            continue
        body=evidence["body"]
        join=body.get("join") or {}
        if join:
            bind_pair_version(join["context"].get("pair_version"))
        ref=join.get("request") or body.get("execution")
        if ref:
            if ref in deliveries:
                raise ValueError("An exact join delivery was published twice")
            deliveries[ref]=dict(request=ref,backend=body["backend"],cutoff=evidence["cutoff"],
                pairs=len(join["pairs"]) if join else None,consumer="exact-relation-join" if join else "relation-execution")
            if "window_review" in join:
                deliveries[ref]["window_review"]=join["window_review"]
    for path in (base/"compression").glob("*.json"):
        data=load(path)
        if digest(data)!=path.stem:
            raise ValueError("Compression cost ledger digest changed")
        receipt=base/"compression-publication"/path.name
        if not receipt.is_file():
            continue
        published=load(receipt)
        if published["id"]!=path.stem or published["stored_bytes"]!=path.stat().st_size:
            raise ValueError("Compression publication differs from its physical artifact")
        if "exact_joins" in data:
            physical=checked_join_account(data["exact_joins"],data["decisions"],deliveries,expected_version)
            physical["verified_suggestions"]=checked_join_factor_suggestions(public,data["exact_joins"],data["decisions"])
            physical["window_feedback"]=checked_join_window_feedback(public,data["exact_joins"],data["decisions"],deliveries)
            generations={r["generation"] for r in outcomes["exact_join_workload"]}
            if physical["generation"] in generations:
                raise ValueError("Physical join process was counted more than once")
            outcomes["exact_join_workload"].append(physical)
        for row in data["decisions"]:
            op=row.get("operands")
            if not op or "total" not in row:
                continue
            artifacts={}
            for name in ("alternative","direct"):
                obj=op[name]
                if obj.get("storage")=="zlib-decoded":
                    if (name!="direct" or row["kind"]!="raw" or row["consumer"]!="cognitive-owner-reader"
                            or op["alternative"].get("storage")!="blobs" or obj.get("created_bytes")!=0):
                        raise ValueError("Invalid reversible compression operand")
                    raw=zlib.decompress(artifacts["alternative"])
                else:
                    directory=public/"blobs" if obj.get("storage")=="blobs" else base/"compression-operands"
                    raw=(directory/obj["sha256"]).read_bytes()
                if len(raw)!=obj["bytes"] or sha256(raw).hexdigest()!=obj["sha256"]:
                    raise ValueError("Compression operands differ from the measured artifacts")
                artifacts[name]=raw
            a,b=artifacts["direct"],artifacts["alternative"]
            kind=row["kind"]
            if kind=="relation" and row["consumer"]=="exact-relation-join":
                env=op["context"]
                directory=public/"blobs" if env.get("storage")=="blobs" else base/"compression-operands"
                raw=(directory/env["sha256"]).read_bytes()
                if sha256(raw).hexdigest()!=env["sha256"] or len(raw)!=env["bytes"]:
                    raise ValueError("Join instance certificate changed its frozen request")
                equal=checked_join_compression(row,json.loads(raw),json.loads(a),json.loads(b))
                if row.get("shared_output_material") and (not equal or op["direct"]["sha256"]!=op["alternative"]["sha256"] or
                        row["account"]["direct_storage"] or row["account"]["alternative_storage"] or
                        row["account"]["common_storage"]!=row["total"]["record_ns"]):
                    raise ValueError("A shared pair certificate was charged to only one exact route")
            elif kind=="raw":
                equal=zlib.decompress(b)==a
            elif kind=="search":
                equal=set(map(tuple,json.loads(a)))==set(map(tuple,json.loads(b)))
            elif kind=="state":
                env=op.get("context")
                if not env:
                    continue
                directory=public/"blobs" if env.get("storage")=="blobs" else base/"compression-operands"
                c=(directory/env["sha256"]).read_bytes()
                if sha256(c).hexdigest()!=env["sha256"] or len(c)!=env["bytes"]:
                    raise ValueError("Concrete policy model changed")
                equal=all(state_policy(json.loads(c),json.loads(choice)) for choice in (a,b))
            else:
                equal=json.loads(a)==json.loads(b)
            if row["status"]=="materialized" and not equal:
                raise ValueError("Chosen alternate changed its compiled observation")
            if row["consumer"] in ("three-relation-join","three-relation-join/v2","three-relation-join/v3"):
                joins=data["exact_joins"]
                if (kind!="relation" or joins["galley"]!="0.2.2" or row["paired_trials"]<1 or
                        row["dependency"]!=digest(row["reads"]) or len(row["reads"])!=3):
                    raise ValueError("Three-input delivery has no paired physical comparison")
                plan=(joins["generation"],row["scope"],row["dependency"])
                if row["consumer"] in ("three-relation-join/v2","three-relation-join/v3"):
                    checked_three_join_deliveries(public,row,joins["generation"],ordered_fragments.pop(plan,None))
                elif row["account"]["alternative_served"]:
                    confirmed[plan]+=row["account"]["alternative_served"]
            total=row["total"]
            required={n+u for n in ("direct","alternative","verification","setup","lookup","reuse","record") for u in ("_ns","_allocated")}
            if "record_storage_bytes" in total:
                required.add("record_storage_bytes")
                occupied=sum(v.get("created_bytes",0) for v in op.values() if v is not None)
                if occupied>total["record_storage_bytes"]:
                    raise ValueError("Materialized witness bytes were omitted from cumulative storage")
            if total.get("direct_ns",-1)<row["baseline_ns"] or total.get("verification_ns",-1)<row["verification_ns"]:
                raise ValueError("Cumulative work cannot cover the last paired trial")
            if set(total)!=required or any(type(v)!=int or v<0 for v in total.values()) or row["uses"]<row["paired_trials"]:
                raise ValueError("Compression report lacks cumulative work")
            if "basis" in row:
                b=row["basis"]
                def average(total,n):
                    return (total+max(1,n)-1)//max(1,n)
                measured=lambda plan:sum(b[plan+k] for k in ("_exclusive","_nested","_bridge"))
                estimate=dict(direct=average(measured("direct"),b["direct_calls"])+average(b["direct_storage"],b["direct_served"]),
                    alternative=average(measured("alternative"),b["alternative_calls"])+
                    average(b["prepared"]+b["maintenance"]+b["proof"]+b["alternative_storage"],b["alternative_served"])+
                    average(b["lookups"],b["requests"]),common=average(b["common_storage"]+b["lock_wait"],b["requests"]))
                if (row["estimate"]!=estimate or row["account"]["direct_served"]+row["account"]["alternative_served"]!=row["uses"]
                        or row["objective"]=="elapsed_ns" and (row["baseline"],row["alternative"])!=(estimate["direct"],estimate["alternative"])):
                    raise ValueError("Physical choice lost the measured cost or counted hypothetical reuse")
            trial=(row["alternative"]<row["baseline"])
            if row["status"] in ("materialized","retained_source") and trial!=(row["status"]=="materialized"):
                raise ValueError("Physical choice contradicts the measured objective")
            outcomes[kind].append({"scope":row["scope"],"consumed_by":row["consumer"],"equivalent":equal,
                "status":row["status"],"uses":row["uses"],"paired":row["paired_trials"],
                "total":total,"publication_ns":published["elapsed_ns"],"objective":row["objective"]})
    # Identical deliveries are content-addressed once. Every frozen result
    # must still map to a real, selected call in this process generation.
    if ordered_fragments or fragments.keys()!=confirmed.keys() or fragments-confirmed:
        raise ValueError("Three-input join receipt and delivered physical calls disagree")
    return dict(outcomes)


def type_sort(text,registry,slots):
    stream=iter(re.findall(r"[^()\s]+|[()]",text))
    def visit(token):
        if token.startswith("$"):
            return slots[int(token[1:])]
        if token!="(":
            if re.fullmatch(r"i-?\d+",token):
                return "Integer"
            if re.fullmatch(r"color\d+",token):
                return "Color"
            return registry[token][1]
        name=next(stream)
        args=[]
        for t in stream:
            if t==")":
                break
            args.append(visit(t))
        if args!=registry[name][0]:
            raise ValueError("Source term failed typed substitution")
        return registry[name][1]
    result=visit(next(stream))
    if next(stream,None) is not None:
        raise ValueError("Malformed typed source term")
    return result


def typed_sources(public,defs,sources,*,original=None):
    valid=[]
    if not sources:
        return valid,[]
    folder=public/"publication"
    from scripts.v14_public_prefix import public_library_head
    record=load(folder/("construction-"+public_library_head(folder.parent)["construction"]+".json"))
    types={r["symbol"]:(r["inputs"],r["output"]) for r in record["signature"]["operators"]}
    types.update({ref:(d["parameter_sorts"],d["result_sort"]) for ref,d in defs.items()})
    for e in record["evidence"]:
        ref=e["stable_id"]
        if e["events"] not in sources.get(ref,()):
            continue
        d=defs[ref]
        used=re.findall(r"\?#(\d+)",d["pattern_text"])
        for term,args,slots in zip(e["inputs"],e["substitutions"],e["slot_sorts"],strict=True):
            if [type_sort(a,types,slots) for a in args]!=d["parameter_sorts"] or type_sort(term,types,slots)!=d["result_sort"]:
                raise ValueError("Anti-unification changed an input's port sort")
        valid.append({"definition":ref,"events":e["events"],"shared":len(used)>len(set(used))})
    rejected=[]
    raw=grounded_inputs(public,original=original)
    for path in (public/"learning").glob("*/observations.json"):
        for binding in load(path).get("bindings",{}).values():
            for e in binding.get("type_rejections",()):
                if "source" not in e or not 0<=e["parameter"]<len(defs[e["definition"]]["parameter_sorts"]):
                    continue
                raw_tree=unpack_term(e["source"],defs)
                if not any(e["port"]<len(v) and raw_tree==v[e["port"]] for v in raw.get(binding["event_ref"],())):
                    raise ValueError("Type rejection did not use its real effect port")
                stream=iter(re.findall(r"[^()\s]+|[()]",e["source"]))
                def parse(t):
                    if t!="(":
                        return t
                    name=next(stream); children=[]
                    for token in stream:
                        if token==")":
                            break
                        children.append(parse(token))
                    return (name,children)
                def render(tree):
                    return tree if isinstance(tree,str) else "("+tree[0]+" "+" ".join(map(render,tree[1]))+")"
                actual_node=parse(next(stream))
                parameter_node=defs[e["definition"]]["body"]
                for step in e["path"]:
                    actual_node=actual_node[1][step-1]
                    parameter_node=parameter_node["args"][step-1]
                if parameter_node.get("kind")!="Param" or parameter_node.get("index")!=e["parameter"] or render(actual_node)!=e["input"]:
                    raise ValueError("Mismatched parameter is not the node at the recorded source position")
                expected=defs[e["definition"]]["parameter_sorts"][e["parameter"]]
                actual=type_sort(e["input"],types,e["slots"])
                if expected!=e["expected"] or actual!=e["actual"] or expected==actual:
                    raise ValueError("Unsound typed term rejection")
                rejected.append({"event":binding["event_ref"],"definition":e["definition"]})
    return valid,rejected


def shared_frames(public,events,*,source=None):
    source=source or public
    sources=defaultdict(set)
    result={}
    for eid,e in events.items():
        path=public/"grounding"/(eid+".json")
        if not path.is_file():
            continue
        g=load(path)
        if not any(isinstance(row,dict) and row.get("shared_frame") for row in g.get("frames",())):
            continue
        if g.get("event")!=eid or g.get("response_blob")!=e["response_blob"]:
            raise ValueError("Shared grounding uses a different event")
        originals=public_response(source,e)["frame"]
        for i,(row,frame) in enumerate(zip(g["frames"],originals,strict=True)):
            ref=row.get("shared_frame")
            if not ref:
                continue
            m=load(public/"learning"/"public-frames"/(ref+".json"))
            h,w=len(frame),len(frame[0])
            expected=bytes(x for line in frame for x in line)
            owner=m["owner"]
            if digest([[h,w],sha256(expected).hexdigest()])!=ref or m["dimensions"]!=[h,w] or row["frame"]!=i:
                raise ValueError("Shared frame changed phase, dimensions or raw pixels")
            if ref not in result:
                chunks=[]
                for j,k in enumerate(owner["chunks"],1):
                    payload=(public/"blobs"/k).read_bytes()
                    if sha256(payload).hexdigest()!=k:
                        raise ValueError("Stored frame chunk identity changed")
                    chunks.append(payload if j in owner.get("raw_chunks",()) else zlib.decompress(payload))
                if b"".join(chunks)!=expected or len(expected)!=owner["bytes"] or owner["sha256"]!=sha256(expected).hexdigest():
                    raise ValueError("Original SDK pixels differ after physical frame decompression")
                result[ref]=True
            sources[ref].add((eid,i))
    return [{"frame":r,"distinct_events":len({e for e,i in v}),"uses":len(v)} for r,v in sources.items() if len(v)>1]


def check_count_scope(change,e,events,public,live):
    if (change["event"]!=e["event_id"] or change["before"]!=e["before_ref"] or change["action"]!=e["action"] or
            change["source"] not in events or events[change["source"]]["sequence"]>=e["sequence"]):
        raise ValueError("Count scope refinement has no earlier original parent")
    pre=public_response(public,events[e["before_ref"]]);post=public_response(public,e)
    if pre["levels_completed"]!=post["levels_completed"] or post.get("full_reset"):
        raise ValueError("Independent object count crossed a scene boundary")
    before,after=pre["frame"][-1],post["frame"][-1]
    old=change["before_exclusions"]; new=change["exclusions"]
    incoming={binding_read(b,before)[0] for b in new}-{binding_read(b,before)[0] for b in old}
    if not incoming:
        raise ValueError("Count refinement omitted the newly discovered meter boundary")
    def contract(ref,all_visible,exclusions):
        return {"family":"count","instance":ref,"unit":"discrete-component","capacity":None,"meters":live,
            "source":{"include_displays":all_visible,"template":change["template"],"exclusions":exclusions,"visibility":change["visibility"]}}
    previous=contract(change["old_scope"],change["from_all_visible"],old)
    updated=contract(change["new_scope"],False,new)
    past,future=public_components(before),public_components(after)
    x,members=scoped_read(updated,before,past)
    y,others=scoped_read(updated,after,future)
    old_values=[scoped_read(previous,f,groups)[0] for f,groups in ((before,past),(after,future))]
    if (x is None or y is None or change["new_reading"]!={"event":e["event_id"],"before":x,"after":y} or
            previous["instance"]==updated["instance"]):
        raise ValueError("Rebound count disagrees with the original input, output or scope")
    return {**change,"prior_readings":old_values,"state":"competing_all_visible" if change["from_all_visible"]
        else "suspended_membership" if None in old_values else "distinct_observed_domain"}


def observe(public: Path, *, mechanisms=None, functions=None):
    numeric=observe_numeric(public)
    defs,proofs=construction_sources(public)
    events={e["event_id"]:e for p in (public/"events").glob("*.json") for e in [load(p)]}
    used=defaultdict(list)
    relation_calls=defaultdict(list)
    domain_use=[]
    replacements=defaultdict(list)
    count_refinements=[]
    remote=[]
    adopted=set()
    earlier=set()
    for e in sorted(events.values(),key=lambda r:r["sequence"]):
        path=public/"decisions"/(e["command_ref"]+".json")
        if not path.is_file():
            earlier.add(e["event_id"])
            continue
        prediction=public/"predictions"/path.name
        if prediction.is_file():
            d,pred=read_public_decision_and_prediction(public,path.name)
        else:
            d,pred=read_public_decision(public,path.name),None
        adopted.update((e["event_id"],p["query_ref"]) for p in d.get("adopted_proofs",()) if p.get("kind")=="effect")
        if pred is not None:
            scopes=pred.get("predicted_values",{})
            for q in d.get("effect_declarations",()):
                if q.get("relation_reads"):
                    if q["before_ref"]!=e["before_ref"] or q["action"]!=e["action"] or scopes["claim-"+q["query_ref"]].get("relation_reads")!=q["relation_reads"]:
                        raise ValueError("A consumed relation changed between forecast and dispatch")
                    for call in q["relation_reads"]:
                        relation_calls[call["definition"]].append((e["event_id"],q["query_ref"],call))
                key=q.get("numeric_scope")
                scope=scopes.get("numeric-scope-"+key) if key else None
                if scope and scope["family"]=="count":
                    domain_use.append((e["event_id"],scope["instance"],scope["source"]["template"],q))
            receipt=public/"checks"/path.name
            if receipt.is_file():
                check=load(receipt)
                policy=d.get("relation_policy") or {}
                checked=check.get("relation_policy_feedback") or {}
                if policy and checked.get("definition")==policy.get("definition") and checked.get("event")==e["event_id"]:
                    for context,branches in ((e["before_ref"],policy.get("branches",())),(e["event_id"],checked.get("branches",()))):
                        for choice in branches:
                            if choice.get("guard_ref") and isinstance(choice.get("outcome"),bool):
                                used[policy["publication"],policy["definition"],choice["guard_ref"]].append((e["event_id"],context,choice["outcome"]))
                for proposal in check.get("count_domain_refinements",()):
                    measured=check["evidence"]
                    live=list(measured["live_meters"])
                    for effect in measured["effects"]:
                        ctx=effect["context"]
                        if effect["family"]=="measurement":
                            live.append(ctx["binding"])
                        if effect["family"]=="count":
                            live.extend(ctx["domain"]["exclusions"])
                    count_refinements.append(check_count_scope(proposal,e,events,public,live))
                for change in check.get("revisions",()):
                    if change.get("domain_continuous") and change.get("event_ref")==e["event_id"]:
                        replacements[e["event_id"]].append(change)
                if e["action"]["id"]==6 and any("qualification" in q for q in d.get("effect_declarations",())):
                    from scripts.v14_public_validation import checked_query_contracts
                    prior=public_response(public,events[e["before_ref"]])
                    resp=public_response(public,e)
                    facts,_=checked_query_contracts(d,check,pred,e,prior,resp,earlier)
                    before,after=prior["frame"][-1],resp["frame"][-1]
                    owner,view,_=components(before,False)
                    clicked=view[owner[e["action"]["x"],e["action"]["y"]]][1]
                    for f in facts:
                        cells={(x,y) for x,y,_ in f["support"]}
                        if f["status"]=="supported" and cells.isdisjoint(clicked) and any(before[y][x]!=after[y][x] for x,y in cells):
                            remote.append({"event":e["event_id"],"query":f["ref"],"sources":f["reads"]})
        earlier.add(e["event_id"])
    factors=factor_evidence(public,events,used,relation_calls)
    typed,rejections=typed_sources(public,defs,proofs)
    guard=guard_evidence(public,events)
    compression=compressions(public)
    validated=numeric["P20.numeric_domain"][1]["verified_queries"]
    consumed=numeric["P25.constructed_definition"][1]["prospective_uses"]
    physical={"raw","relation","algebra","semantic","program","state","search"}
    preserved={k for k,v in compression.items() if k in physical and
        any(r["equivalent"] and r["uses"]>1 and r["paired"] and "record_storage_bytes" in r["total"] for r in v)}
    revisions=[]
    checked={(r["event"],r["query"]):r["status"] for r in validated}
    by_version=defaultdict(list)
    for event,scope,template,q in domain_use:
        by_version[q["definition_version"]].append((event,scope,template,q))
    for event,changes in replacements.items():
        for change in changes:
            for old,scope,template,q in by_version[change["withdrawn"]]:
                if old!=event or q["query_ref"] not in change.get("refuted_queries",()) or checked.get((event,q["query_ref"]))!="refuted":
                    continue
                if any(digest(change[k+"_meaning"])!=change[k+"_semantics"] for k in ("parent","replacement")):
                    raise ValueError("Revised domain meaning differs from declared ancestry")
                for later,new,t,r in by_version[change["replacement"]]:
                    if (events[later]["sequence"]>events[event]["sequence"] and new!=scope and t==template and
                            q["port"]==r["port"] and q["semantic_digest"]==change["parent_semantics"] and
                            r["semantic_digest"]==change["replacement_semantics"] and checked.get((later,r["query_ref"]))=="supported"):
                        revisions.append({"counterexample":event,"old_scope":scope,"event":later,"new_scope":new})
    for change in count_refinements:
        if change["state"]!="suspended_membership":
            continue
        for use,new,template,q in by_version[change["replacement_version"]]:
            if (new==change["new_scope"] and events[use]["sequence"]>events[change["event"]]["sequence"] and
                    checked.get((use,q["query_ref"]))=="supported" and (use,q["query_ref"]) in adopted):
                revisions.append({"prior":change["source"],"suspended":change["event"],"old_scope":change["old_scope"],
                    "new_scope":new,"event":use,"applied_query":q["query_ref"]})
    roles=numeric["P18.joint_support"][1]["joint_writes"]
    phase=numeric["P21.numeric_phase"][1]["delayed_queries"]
    resource_uses=[r for r in validated if r["family"] in ("measurement","count") and (r["event"],r["query"]) in adopted]
    reuse_ids={r["definition"] for r in consumed}
    parts={"remote":bool(remote),"typed_resource":bool(resource_uses),"registered":bool(consumed),"multi_object":bool(roles),
        "condition":any(r["guard"] for r in validated),
        "history":any(any(k=="previous-public-action" for k,v in r["guard"]) for r in validated)}
    stochastic=stochastic_pruning(public,events)
    deterministic=(any(r["complete"] and r["raw_checked"] and "has_adequate_subset" in r["dispositions"] for r in guard) and
        any(r["parent"] and r["raw_checked"] and "revalidated_minimal" in r["dispositions"] for r in guard) and
        any(not r["complete"] for r in guard))
    protected=any(r["status"]=="stochastic_survived" for r in stochastic)
    guarded=bool(deterministic and protected and any(v["guard"] and v["status"]=="refuted" for v in validated))
    factored=any(set(r["truths"])=={"0","1","?"} and r["used"] and r["rectangles"] for r in factors)
    from tests.bench.v14_acceptance_verdicts import dimensions
    extended={}
    shared=shared_frames(public,events)
    if preserved:
        from tests.bench.v14_computation_process import observe as computations
        from tests.bench.v14_program_process import observe as programs
        if mechanisms is None:
            mechanisms=computations(public)
        if functions is None:
            functions=programs(public)
        fulfilled=lambda k: (functions if k in functions else mechanisms)[k][0] is True
        extended={"raw":bool(any(r["distinct_events"]>1 for r in shared) and fulfilled("P09")),"relation":all(map(fulfilled,("P10","P11","P15","I03"))),
            "algebra":all(map(fulfilled,("P16","I05","I06"))),
            "semantic":bool(factored and typed and consumed and revisions),
            "program":all(map(fulfilled,("P34","P35","P36"))),
            "state":all(map(fulfilled,("P30","P31","P33","I16"))),"search":guarded and fulfilled("P41") and fulfilled("I13")}
    return {
        "P26":dimensions({"observed":parts,"resources":resource_uses,"remote":remote,"role_writes":roles,"delayed":phase},parts),
        "P27":(bool(factored),{"factor_views":factors}),
        "P32":(bool(rejections and any(r["shared"] and r["definition"] in reuse_ids for r in typed)),{"verified_sources":typed,"real_type_rejections":rejections,"used":consumed}),
        "P40":(guarded,{"finite_guard_proofs":guard,"verified_stochastic_fates":stochastic,"pending_frontier":any(not r["complete"] for r in guard)}),
        "P42":dimensions({"physical_consumers":sorted(preserved),"categories":compression,
            "shared_public_frames":shared,"extended_semantics":extended,"missing_physical":sorted(physical-preserved)},
            {k:k in preserved and extended.get(k) for k in physical}),
        "compression_preservation_and_cost":dimensions({"certified_families":sorted(preserved),"categories":compression},
            {k:k in preserved for k in physical}),
        "open_definition_reuse":(bool(any(r["definition"] in reuse_ids for r in typed)),{"grounded_definitions":typed,"confirmed_uses":consumed}),
        "public_domain_revision":(bool(revisions),{"revisions":revisions,"source_bound_domain_proposals":count_refinements}),
    }

def recorded(directory,public):
    """Diagnostic rescan of a native producer's outputs with the original ground truth kept read-only."""
    events={r["event_id"]:r for path in (public/"events").glob("*.json") for r in [load(path)]}
    cache={}
    factors=[]
    for form in load(directory/"recorded-factors.json"):
        v=form["view"]
        factors.append({"source":form.get("role_origin"),"truth":sorted(raw_factor_view(public,events,form,cache)),
            "cells":len(v["rows"])*len(v["attributes"]),"rectangles":len(v["factors"])})
    guards=guard_evidence(directory,events,source=public)
    return {"game":load(public/"arc-source.json")["game_id"],"factors":factors,
        "guard_proofs":len(guards),"raw_guard_certificates":sum(r["raw_checked"] for r in guards),
        "revalidated_frontiers":sum("revalidated_minimal" in g["dispositions"] for g in guards),
        "unfinished_frontiers":sum(not r["complete"] for r in guards),
        "verified_physical_requests":{k:len(v) for k,v in compressions(directory).items()},
        "reused_original_frames":shared_frames(directory,events,source=public)}


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser()
    cli.add_argument("--public",type=Path,required=True)
    cli.add_argument("--recorded",type=Path)
    args=cli.parse_args()
    print(json.dumps(recorded(args.recorded,args.public) if args.recorded else observe(args.public),sort_keys=True))

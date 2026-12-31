"""Reconstruct the exact cases and observable disagreements from frozen inputs."""
from collections import Counter
from itertools import product

from scripts.v22_factor_uses import evaluate_mask, mask_inputs
from scripts.v22_operational import digest, require

LANGUAGE = "before/member-1/bool-pair/lexicographic/v1"
LABELS = list(product((False, True), repeat=2))
TABLES = [tuple(r for r, yes in zip(LABELS, present, strict=True) if yes)
          for present in product((False, True), repeat=4) if any(present)]
CASES = [(table, row) for table in TABLES for row in table]
POSITIONS = {case: i for i, case in enumerate(CASES, 1)}


def indices(columns):
    require(len(columns) == 2 and len(columns[0]) and all(type(x) is bool for col in columns for x in col),
            "outside the two ordered Boolean columns")
    rows = list(zip(*columns, strict=True))
    domain = tuple(sorted(set(rows)))
    return [POSITIONS[domain, row] for row in rows]


def signature(program):
    values = []
    for table in TABLES:
        values.extend(evaluate_mask(list(zip(*table, strict=True)), program))
    require(len(values) == 32, "missing Boolean cases")
    seen = []

    def visit(i):
        if i not in seen:
            for operand in program[i-1]["args"]:
                visit(operand)
            seen.append(i)

    visit(len(program))
    require(seen == list(range(1, len(program)+1)), "misordered binding graph")
    return sum(int(value) << j for j, value in enumerate(values))


def fibre_check(tables):
    seen, failures, marked = {}, [], set()
    for j, (columns, truth) in enumerate(tables, 1):
        members = list(zip(*columns, strict=True))
        domain = frozenset(members)
        for i, (r, target) in enumerate(zip(members, truth, strict=True), 1):
            k = domain, r
            a, b, bit = seen.setdefault(k, (j, i, target))
            if bit != target and k not in marked:
                failures.append([[a, b], [j, i]])
                marked.add(k)
    return dict(checked=len(seen), conflicts=failures)


def split(codes):
    output = []

    def visit(group):
        for bit, (table, row) in sorted(enumerate(CASES, 1), key=lambda t: len(t[1][0])):
            yes = [i for i in group if codes[i-1] >> (bit-1) & 1]
            if not yes or len(yes) == len(group):
                continue
            no = [i for i in group if not (codes[i-1] >> (bit-1) & 1)]
            output.append(dict(bit=bit, rows=list(map(LABELS.index, table)), member=table.index(row)+1,
                               no=no, yes=yes))
            visit(no)
            visit(yes)
            return

    visit(range(1, len(codes)+1))
    return output


def verify_target(target, tables):
    known = positive = 0
    for columns, truth in tables:
        for i, b in zip(indices(columns), truth, strict=True):
            pos = 1 << (i-1)
            require(not (known & pos) or bool(positive & pos) == b, "conflicting Boolean fibre")
            known |= pos
            positive |= pos * int(b)
    require(target == dict(state="constructed", accepted=positive, covered=known,
                           extensions=1 << (32-known.bit_count()), known=target["known"], answer=target["answer"])
            and signature(target["known"]) == known and signature(target["answer"]) == positive,
            "unproved partial coverage")


def verify_certificate(proof, tables, ports, owners, graphs):
    item = proof["certificate"]
    programs = proof["programs"]
    values = [] if ports else list(map(signature, programs))
    if not ports:
        verify_target(item["target"], tables)
    grouped = {}
    for j, owner in enumerate(owners):
        if owner:
            group = grouped.setdefault(owner if ports else values[j], [])
            if owner not in group:
                group.append(owner)
    classes = list(grouped.values())
    if not ports and len(classes) > 1 and len(graphs) == 1:
        classes = [[1]]
    codes = [] if ports else list(grouped)
    agreement = 0
    if codes:
        agreement = sum(1 << i for i in range(32) if len({code >> i & 1 for code in codes}) == 1)
    expected = dict(language=None if ports else LANGUAGE, ports=ports, owners=owners, classes=classes,
                    values=values, complete=fibre_check(tables), target=None if ports else item["target"],
                    splits=split(codes), agreement=None if ports else agreement)
    require(digest(expected) == digest(item), "changed binding equivalence, class, coverage or separator")
    return classes, codes


def representatives(graphs, classes):
    return [min(cls, key=lambda i: (len(graphs[i-1]), i)) for cls in classes]


def remember(review, job, schema, a, b, width, portable, graphs, classes, codes, at):
    ids = representatives(graphs, classes)
    review.disputes.setdefault(schema, {})[job] = dict(a=a, b=b, id=job, through=at, ids=ids, codes=codes,
                                                       width=width, graphs=graphs, portable=portable,
                                                       roots=set(a["roots"]+b["roots"]), decisions=[],
                                                       parents={a["parent"], b["parent"]})


def questions(review, p, x, roots, before, at):
    from scripts.v22_factor_uses import evaluate
    output = []
    for d in review.disputes.get(p["schema"], {}).values():
        if p["id"] in d["parents"] or d["through"] >= at or not d["roots"].isdisjoint(roots):
            continue
        idx = p["index"]
        cases = indices([evaluate(x, idx, d[w]["replacement"])[0] for w in ("a", "b")]) if d["codes"] else []
        masks = []
        for j, i in enumerate(d["ids"]):
            actual = evaluate(x, idx, d["graphs"][i-1])[0]
            if cases:
                require(actual == [bool(d["codes"][j] >> (k-1) & 1) for k in cases], "changed substitution")
            masks.append([a and b for a, b in zip(actual, mask_inputs(x, idx)[0], strict=True)])
        guaranteed = len(masks)-max(Counter(map(tuple, masks)).values())
        body = dict(id=d["id"], parent=p["id"], at=at, through=d["through"], ids=d["ids"],
                    cases=cases, masks=masks, guaranteed=guaranteed)
        output.append(dict(body, binding=digest([before, body])))
    return output


def resolve(review, pairs, answers, actual, event, group, at, out):
    from scripts.v22_factor_bindings import ancestry, register
    from scripts.v22_factor_implementations import link_for
    from scripts.v22_factor_edits import abstract, induction
    from python.compute.src.tddesc_compute.worker import digest as wire_digest
    best = {}
    for x, use in pairs:
        for p in use["edits"]:
            for q in p["distinctions"]:
                out["factor_binding_compatible_prefix"] += 1
                if q["guaranteed"] > best.get(q["id"], (None, None, dict(guaranteed=0)))[2]["guaranteed"]:
                    best[q["id"]] = x, p, q
    require(len(answers) == len(best), "missing settled distinctions")
    for (x, p, q), result in zip(best.values(), answers, strict=True):
        schema, job = p["schema"], q["id"]
        d = review.disputes[schema][job]
        a, b = d["a"], d["b"]
        expected = dict(id=job, parent=p["id"], binding=q["binding"], kept=[], link=None)
        if review.live.get(schema, {}).get("id") != b["ancestor"]:
            expected.update(state="superseded")
        elif not d["roots"].isdisjoint((event, group)):
            expected.update(state="overlap")
        else:
            truth = [a == actual[i-1] and a != b for i, a, b in zip(
                x["sites"], x["images"][p["index"]-1], x["images"][0], strict=True)]
            kept = [i for i, mask in enumerate(q["masks"], 1) if mask == truth]
            expected.update(kept=kept, state="refuted" if not kept else "ambiguous")
            require(len(d["ids"])-len(kept) >= q["guaranteed"], "wrong guaranteed elimination")
            out["factor_binding_observed_split"] += 1
            out["factor_binding_eliminated"] += len(d["ids"])-len(kept)
            d["roots"].update((event, group))
            d["parents"].add(p["id"])
            d["decisions"].append(dict(parent=p["id"], roots=[event, group]))
            d["through"] = at
            d["ids"] = [d["ids"][i-1] for i in kept]
            if d["codes"]:
                d["codes"] = [d["codes"][i-1] for i in kept]
            if len(kept) <= 1:
                del review.disputes[schema][job]
            if len(kept) == 1:
                chain = ancestry(review, b["ancestor"])
                graph = d["graphs"][d["ids"][0]-1]
                body = abstract(dict(a, replacement=graph), dict(b, replacement=graph), d["width"])
                if wire_digest(body) in [r["definition"] for r in chain]:
                    expected.update(state="unchanged")
                else:
                    rule = induction(a, b, d["width"], chain, composition=graph, published=at,
                                     decisions=d["decisions"])
                    link = link_for(review, schema, d["portable"], rule)
                    expected.update(state="generated", link=link)
                    register(review, schema, d["portable"], result["link"], rule, out)
        require(digest(expected) == digest(result), "changed binding decision")

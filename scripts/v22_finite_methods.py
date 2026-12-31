"""Reconstruct the exact origins of a learned finite search method."""
from itertools import accumulate

from scripts.v22_finite_discovery import application, normalized, search
from scripts.v22_operational import digest, require
from scripts.v22_program_bounds import Accelerator, recipes, signature


def seal(**fields):
    return dict(**fields, seal=digest(fields))


def validate(record):
    require(record["seal"] == digest({k: v for k, v in record.items() if k != "seal"}),
            "changed method record")


def removal(term, counts):
    sums = list(accumulate(counts, initial=0))
    inputs = list(range(1, len(counts)+1)) if term["port"] == 1 else sums[:-1]
    targets = counts if term["goal"] == 1 else sums[1:]
    drops = []
    for i in range(len(term["word"])):
        word, args = list(term["word"]), list(term["args"])
        del word[i], args[i]
        drops.append(next((j for j, (x, y) in enumerate(zip(inputs, targets, strict=True), 1)
                           if application(x, word, args) != y), 0))
    return drops


def usable(method, parent, roots, epoch, invalid):
    if parent in invalid:
        return "withdrawn"
    if method is None:
        return "absent"
    validate(method)
    if not invalid.isdisjoint([method["seal"], *method["lineage"], *method["roots"]]):
        return "withdrawn"
    if epoch <= method["through"]:
        return "order"
    if parent in method["parents"] or not set(roots).isdisjoint(method["roots"]):
        return "overlap"
    return "bound"


def propose(blocks, *, parent, roots, epoch=0, method=None, invalid=(), extent=None, frame=None,
            budget=65536):
    require(type(epoch) is int and epoch >= 0 and isinstance(parent, str) and parent, "unbound parent")
    known = (epoch > 0 and len(roots) == len(blocks) and all(isinstance(x, str) and x for x in roots)
             and len(set(roots)) == len(roots) and set(roots).isdisjoint(invalid))
    state = usable(method, parent, roots, epoch, set(invalid)) if known else "missing"
    active = state == "bound"
    engine = Accelerator(method["program"]) if active else None
    answer = search(blocks, engine, extent=extent, frame=frame, budget=budget)
    return seal(parent=parent, epoch=epoch, roots=list(roots) if known else [], state=state,
                used=method["seal"] if active else None,
                parents=method["parents"] if active else [],
                dependencies=[method["seal"], *method["lineage"], *method["roots"]] if active else [],
                usage=engine.usage if active else None, counts=list(map(len, blocks)),
                answer=answer, authority=False)


def settle(packet, actual, confirmation, *, invalid=()):
    validate(packet)
    answer = packet["answer"]
    cert = answer["certificate"]
    offered = answer["state"] == "solved"
    labels, _ = normalized([actual], cert["extent"], None)
    correct = offered and digest(answer["edits"]) == digest(labels[0])
    blocked = [*packet["roots"], *packet["dependencies"], packet["parent"], packet["seal"]]
    fresh = bool(isinstance(confirmation, str) and confirmation and confirmation not in blocked
                 and packet["roots"] and set([*blocked, confirmation]).isdisjoint(invalid))
    lesson = None
    if (correct and fresh and answer["edits"] and len(cert["terms"]) == len(cert["orders"]) == 1
            and packet["state"] in ("absent", "bound")):
        term = cert["terms"][0]
        drops = removal(term, packet["counts"])
        if drops and all(drops):
            shape = dict(role=signature(cert["orders"]), goal=term["goal"], port=term["port"],
                         word=term["word"])
            lesson = seal(parent=packet["parent"], epoch=packet["epoch"],
                          roots=[*packet["roots"], confirmation], used=packet["used"], usage=packet["usage"],
                          issue=packet["seal"], shape=shape, args=term["args"], drops=drops,
                          missed=len(labels[0]))
    return dict(offered=offered, correct=correct, fresh=fresh, lesson=lesson, authority=False)


def induce(left, right, *, ancestor=None, invalid=()):
    if left is None or right is None:
        return None
    validate(left)
    validate(right)
    if not (left["epoch"] < right["epoch"] and left["parent"] != right["parent"]
            and set(left["roots"]).isdisjoint(right["roots"])
            and list(left["args"]) != list(right["args"]) and left["shape"] == right["shape"]):
        return None
    shape = left["shape"]
    code = recipes(shape["word"])
    if code is None:
        return None
    passes = 1
    roots = [*left["roots"], *right["roots"]]
    parents = [left["parent"], right["parent"]]
    lineage = [left["seal"], right["seal"], left["issue"], right["issue"], *parents]
    if ancestor is None:
        if left["used"] or right["used"]:
            return None
    else:
        validate(ancestor)
        if not (all(ancestor["program"][k] == val for k, val in shape.items())
                and set(roots).isdisjoint(ancestor["roots"]) and set(parents).isdisjoint(ancestor["parents"])
                and all(p["used"] == ancestor["seal"] and p["usage"]["contracted"] > 0
                        for p in (left, right))):
            return None
        roots.extend(ancestor["roots"])
        parents.extend(ancestor["parents"])
        lineage.extend([ancestor["seal"], *ancestor["lineage"]])
        passes += ancestor["program"]["passes"]
    if not set([*lineage, *roots]).isdisjoint(invalid):
        return None
    return seal(program=dict(**shape, code=code, passes=passes), parents=parents, roots=roots,
                lineage=lineage, through=right["epoch"], authority=False)


def profile_for(lesson, values, program):
    from scripts.v22_cancellations import profile
    from scripts.v22_program_bounds import inequalities
    require(len(values) == lesson["usage"]["generated"] == len(lesson["roots"])-1 > 1,
            "missing teaching occurrence")
    target = [*values, lesson["missed"]]
    total = list(accumulate(target, initial=0))
    xs = list(range(1, len(target)+1)) if program["port"] == 1 else total[:-1]
    ys = target if program["goal"] == 1 else total[1:]
    word = program["word"]
    require(all(application(x, word, lesson["args"]) == y for x, y in zip(xs, ys, strict=True)),
            "unproved observations")
    require(removal(dict(**lesson["shape"], args=lesson["args"]), values) == lesson["drops"],
            "unproved dependence")
    forms = [inequalities(word, program["code"], x, y) for x, y in zip(xs[:-1], ys[:-1], strict=True)]
    return profile(forms, word, lesson["usage"].get("projection", {}).get("minimum", 0), max(lesson["args"]))


def upgrade(baseline, left, right, a, b):
    for item in (baseline, left, right):
        validate(item)
    require(left["used"] and left["used"] == right["used"] and
            {left["seal"], right["seal"], left["used"]} <= set(baseline["lineage"]),
            "foreign recursive observations")
    x = profile_for(left, a, baseline["program"])
    y = profile_for(right, b, baseline["program"])
    candidates = x.keys() & y.keys()
    if not candidates:
        return None

    def score(pairing):
        saved = [x[pairing]["spared"], y[pairing]["spared"]]
        return -min(saved), -sum(saved), x[pairing]["combined"]+y[pairing]["combined"], pairing

    chosen = min(candidates, key=score)
    program = dict(baseline["program"], passes=1,
                   eliminate=dict(zip(("slot", "left", "right"), chosen, strict=True)))
    record = dict(version="positive-elimination/1", baseline=baseline["seal"],
                  passes=baseline["program"]["passes"], available=len(candidates),
                  examples=[x[chosen], y[chosen]])
    return seal(program=program, parents=baseline["parents"], roots=baseline["roots"],
                lineage=[baseline["seal"], *baseline["lineage"]], through=baseline["through"],
                record=record, authority=False)


def without_upgrade(method):
    validate(method)
    if "record" not in method:
        return None
    program = dict(method["program"], passes=method["record"]["passes"])
    del program["eliminate"]
    baseline = seal(program=program, parents=method["parents"], roots=method["roots"],
                    lineage=method["lineage"][1:], through=method["through"], authority=False)
    require(baseline["seal"] == method["lineage"][0] == method["record"]["baseline"],
            "changed predecessor")
    return baseline


def covers_lesson(prior, lesson, *, typed=True, invalid=()):
    if prior["parent"] != lesson["parent"]:
        return False
    if not typed:
        return True
    if not set(invalid).isdisjoint([prior["seal"], prior["issue"], *prior["roots"]]):
        return False
    if prior["shape"] != lesson["shape"] or prior["used"] != lesson["used"]:
        return False
    if not lesson["used"]:
        return True
    return bool(prior["usage"]["contracted"]) or not lesson["usage"]["contracted"]


def selected(methods, blocks, *, parent, roots, epoch, invalid=(), reconsider=True):
    """Re-evaluate only the signed predecessors of an overlapping method."""
    invalid = set(invalid)
    current = next((m for m in reversed(methods)
                    if invalid.isdisjoint([m["seal"], *m["lineage"], *m["roots"]])), None)
    if (not reconsider or not current or not roots or len(blocks) != len(roots)
            or not all(isinstance(v, str) and v for v in roots)
            or len(set(roots)) != len(roots) or not invalid.isdisjoint(roots)):
        return current
    if usable(current, parent, roots, epoch, invalid) != "overlap":
        return current
    for earlier in reversed(methods):
        if earlier["seal"] in current["lineage"] and usable(earlier, parent, roots, epoch, invalid) == "bound":
            return earlier
    return current

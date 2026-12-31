"""Independent prequential evaluation of whole, explicitly bound program choices."""
from collections import defaultdict

from scripts.v22_operational import digest, require
from scripts.v22_factor_uses import identity, layer

INITIAL = "signed"


def frames(pairs, base, signed):
    overlays = defaultdict(dict)
    blocked = set()
    for x, use in pairs:
        programs = [("slot/"+p, v) for p, v in zip(x["paths"][1:], x["images"][1:], strict=True)]
        programs.append(("factor", use["execution"]["image"]))
        programs.extend(("editor", p["generated"]["image"]) for p in use["edits"] if p["generated"])
        for name, values in programs:
            if values is None:
                continue
            row = overlays[name]
            for k, v in zip(x["sites"], values, strict=True):
                if row.setdefault(k, v) != v:
                    blocked.add(name)
    images = {INITIAL: signed, "unchanged": base}
    for key, row in overlays.items():
        if key not in blocked:
            image = signed.copy()
            for k, v in row.items():
                image[k-1] = v
            images[key] = image
    return images


def scores(history, context, axis):
    result = defaultdict(lambda: [0, 0])
    for row in history:
        if axis and row["context"][axis-1] != context[axis-1]:
            continue
        for name, whole, positions in row["rewards"]:
            result[name][0] += whole
            result[name][1] += positions
    return result


def choose(history, context, axis, ids, images, excluded):
    net = scores(history, context, axis)
    feasible = [k for k in ids if k not in excluded and min(net[k]) >= 0]
    best = max(net[k] for k in feasible)
    ties = [k for k in feasible if net[k] == best]
    agree = all(images[k] == images[ties[0]] for k in ties)
    return dict(id=ties[0] if agree else INITIAL, agreed=agree, options=ties, best=best)


def audit(history, order, pairs, base, signed, selected):
    original = frames(pairs, base, signed)
    names = sorted(original)
    arrays = [tuple(original[k]) for k in names]
    if order["mode"] in ("shadow", "no_discovery", "no_retention") or len(set(arrays)) == 1:
        require(selected is None, "unavailable comparison")
        return
    require(selected is not None, "dropped complete-frame comparison")
    classes = [v+1 for v in identity(arrays)]
    owners = sorted({u["owner"] for _, u in pairs})
    context = [digest(t) for t in [order["selected"], names, [names, classes], owners]]
    domain = sorted(set(names).union(*(row["best"] for row in history)))
    ids = {name: i for i, name in enumerate(domain, 1)}
    event = digest([order["before"], order["anchor"], "complete", context])
    old = [dict(readings=[h["context"]], allowed=[[ids[k] for k in h["best"]]]) for h in history]
    solution = selected["factor"]["solution"]
    layer(old, {"readings": [context]}, 0, event, solution)
    blocked = next((h["blocked"] for h in reversed(history) if h["context"][0] == context[0]), [])
    direct = choose(history, context, 0, names, original, ())
    generated = []
    choices = {k: k for k in names}
    for axis in range(len(context)+1):
        key = "selector/"+str(axis)
        vote = choose(history, context, axis, names, original, blocked)
        choices[key] = vote["id"]
        generated.append(dict(key=key, axis=axis, limit=vote))
    peers = [domain[j-1] for j in solution["options"]]
    if (peers and all(p in original and p not in blocked for p in peers)
            and all(original[p] == original[peers[0]] for p in peers)):
        choices["selector/joint"] = peers[0]
    keys = sorted(choices)
    active = choose(history, context, 0, keys, {k: original[choices[k]] for k in keys}, blocked)
    winner = choices[active["id"]]
    expected = dict(names=names, classes=classes, digest=digest(list(dict.fromkeys(arrays))),
                    context=context, sources=[h["event"] for h in history], history=digest(history),
                    blocked=blocked, factor=dict(purpose=event, domain=domain, solution=solution),
                    direct=direct, generated=generated, programs=keys, concrete=[choices[k] for k in keys],
                    active=active, selected=winner, signature=digest(original[winner]),
                    changed=original[winner] != signed, different=original[winner] != original[direct["id"]],
                    control=False)
    require(digest(selected) == digest(expected) and set(expected["sources"]) <= set(order["reads"]),
            "changed whole prediction or selection history")


def measure(history, choice, paid, pairs, base, signed, actual, retain, event, group, out):
    if not choice:
        require(paid is None, "unissued selector")
        return
    images = frames(pairs, base, signed)
    losses = {k: sum(a != b for a, b in zip(v, actual, strict=True)) for k, v in images.items()}
    best = sorted(k for k in losses if losses[k] == min(losses.values()))
    initial = losses[INITIAL]
    selected = losses[choice["selected"]]
    direct = losses[choice["direct"]["id"]]
    programs = dict(zip(choice["programs"], choice["concrete"], strict=True))
    rewards = [[k, int(losses[v] == 0)-int(initial == 0), initial-losses[v]] for k, v in programs.items()]
    blocked = set(choice["blocked"])
    restored = sorted(k for k, v in programs.items() if retain and k in blocked and not losses[v] and initial > 0)
    retired = [k for k in choice["active"]["options"] if retain and selected > 0 and initial == 0
               and images[programs[k]] == images[choice["selected"]]]
    replayed = choice["changed"] and any(h["context"][0] == choice["context"][0]
                                          and choice["active"]["id"] in h["restored"] for h in history)
    expected = dict(state="measured", original=initial, selected=selected, direct=direct,
                    best=best, rewards=rewards, retired=retired, restored=restored, replayed=replayed,
                    net=int(not selected)-int(not initial), intervention=int(not selected)-int(not direct),
                    positions=initial-selected)
    require(digest(expected) == digest(paid), "incorrect paired selection comparison")
    if retain:
        require(all(h["group"] != group and h["event"] != event for h in history), "reused selector source")
        history.append(dict(event=event, group=group, context=choice["context"], best=best,
                            rewards=rewards, blocked=sorted((blocked-set(restored)) | set(retired)), restored=restored))
    out.update(factor_selection_checked=1, factor_selection_changed=int(choice["changed"]),
               factor_selection_new=int(choice["different"]), factor_selection_restricted=int(bool(retired)),
               factor_selection_restored=int(bool(restored)), factor_selection_replayed=int(replayed))

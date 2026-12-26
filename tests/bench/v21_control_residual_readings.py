"""Shared and command-specific residuals, protected by independent public readings."""

from collections import Counter, defaultdict
from pathlib import Path
import subprocess

from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_control_protocol import digest, require
from tests.bench.v21_target_control_terms import linked, transitions


ARMS = ("old", "shared", "direct", "agreed", "combined")


def classify(atom):
    desired, prior, direct, *other = atom
    require(0 <= desired < 256 and all(-1 <= v < 256 for v in atom), "invalid reader")
    a = prior in (-1, desired)
    b = direct in (-1, desired)
    same = direct == desired
    common = len(other) >= 2 and all(v == desired for v in other)
    return (int(a)+2*b+4*same+8*common+16*(prior == desired)
            +32*(a and b and common)+64*(a and same))


def native(readings, gap, root, batch=192):
    """Canonicalize identical value queries only. Every concrete address keeps its own reader indices."""
    require(batch > 0 and readings and len(set(readings)) == len(readings), "invalid reading quotient")
    by_width = defaultdict(list)
    for i, t in enumerate(readings):
        by_width[len(t)].append(i)
    chunks = [indices[k:k+batch] for indices in by_width.values() for k in range(0, len(indices), batch)]
    lines = [str(len(readings[part[0]]))+" "+" ".join(str(v) for i in part for v in readings[i]) for part in chunks]
    payload = "\n".join([*lines, "end", ""])
    script = Path(__file__).with_suffix(".g")
    app = [gap, "-l", root, "-K", "704m", "-o", "608m", "-b", "-q", "-r", "-A", "--quitonbreak",
           "--alwaystrace", script]
    p = subprocess.run(app, input=payload, capture_output=True, text=True, check=False)
    require(p.returncode == 0, f"CAP failed {p.returncode}: {p.stderr[:2400]}")
    runtime, *answers, footer = p.stdout.splitlines()
    tag, pairs, volume, largest, skipped = footer.split()
    require(tag == "cost" and int(largest) <= batch*batch, "unbounded intermediate domain")
    require(not p.stderr and runtime.startswith("native "), "incomplete native proof")
    codes = [None]*len(readings)
    for part, reply in zip(chunks, answers, strict=True):
        for i, value in zip(part, map(int, reply.split()), strict=True):
            require(value == classify(readings[i]), "CAP binding disagrees with direct predicate")
            codes[i] = value
    return dict(versions=runtime.split()[1:], driver=digest(script), chunks=len(chunks), requested=len(payload),
                returned=len(p.stdout), inputs=readings, codes=codes,
                pairs=int(pairs), pair_domain_sum=int(volume), pair_domain_max=int(largest),
                empty_skips=int(skipped))


def values(writes):
    result = {(x, y): b for x, y, a, b in writes}
    require(len(result) == len(writes), "reader has multiple answers")
    return result


def reading(f):
    return f.status == "hold", values(f.edits | f.held)


def at(pair, e):
    hold, table = pair
    return table.get(e[:2], e[2] if hold else -1)


def bind(q, i, term, claim, models, indices):
    """Only previously signed historical preimages may receive extra assignments."""
    before = bytes.fromhex(q["before"])
    h, w = q["extent"]
    c = tuple(claim["command"])
    target = set(map(tuple, term["target"]))
    inherited = frozenset(map(tuple, claim["writes"]))
    held = frozenset()
    for f in q["local"]["forecasts"]:
        if tuple(f["command"]) == c:
            require(f["status"] != "hold" and set(tuple(e[1:]) for e in f["edits"]) <= inherited,
                    "original commitment withdrawn")
            held = frozenset(tuple(e[1:]) for e in f["held"])
    require(target and target <= inherited and all(0 <= x < w and 0 <= y < h and a == before[y*w+x]
             and a != b for x, y, a, b in inherited), "unbound preimage")
    prior = values(inherited | held)
    peers = [tuple(p) for p in q["commands"] if tuple(p) != c and 1 <= p[0] <= 6]
    require(len(peers) == len(set(peers)) and c in models, "wrong command family")
    direct = models[c]
    readers = [reading(models[k]) for k in (c, *peers)]
    candidates = sorted(direct.edits.union(*(models[k].edits for k in peers)))
    cells = []
    for e in candidates:
        atom = (e[3], prior.get(e[:2], -1), *(at(r, e) for r in readers))
        cells.append((*e, indices.setdefault(atom, len(indices))))
    return dict(index=i, kind=term["kind"], command=c, historical=stamp(claim), target=stamp(term["target"]),
                original=sorted(inherited), held=sorted(held), models=[c, *peers], cells=cells)


def components(cells, subset, width, height):
    # The same grouping applies to an entire coherent proposal. Never retain
    # the non-conflicting half of a simultaneous bidirectional displacement.
    entries = {cells[i][0]+width*cells[i][1]: i for i in subset}
    require(len(entries) == len(subset), "a single reader assigned two colours")
    edits = {p: tuple(cells[i][2:4]) for p, i in entries.items()}
    return [tuple(sorted(entries[p] for p in part))
            for part in linked(edits, transitions(edits), width, height)]


def overlap(groups, cells):
    """Close groups under common address before withdrawing a disputed component."""
    parents = list(range(len(groups)))
    def find(i):
        while i != parents[i]:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    owner = {}
    for n, group in enumerate(groups):
        for k in group:
            prior = owner.setdefault(tuple(cells[k][:2]), n)
            parents[find(n)] = find(prior)
    families = defaultdict(set)
    for n, group in enumerate(groups):
        families[find(n)].update(group)
    return sorted(tuple(sorted(f)) for f in families.values())


def accepted(groups, symbols, mask):
    extra, diagnostics = [], Counter()
    for group in groups:
        if any((symbols[i] & mask) != mask for i in group):
            diagnostics["denied"] += 1
            diagnostics["incompatible"] += sum((symbols[i] & mask) != mask for i in group)
            continue
        residual = [i for i in group if not symbols[i] & 16]
        if residual:
            diagnostics["accepted"] += 1
            extra.extend(residual)
        else:
            diagnostics["already_bound"] += 1
    require(len(extra) == len(set(extra)), "duplicated residual member")
    return dict(extra=sorted(extra), counts=diagnostics)


def finish(role, extent, codes):
    cells = role["cells"]
    h, w = extent
    symbols = [codes[e[4]] for e in cells]
    direct = components(cells, [i for i, c in enumerate(symbols) if c & 4], w, h)
    shared = components(cells, [i for i, c in enumerate(symbols) if c & 8], w, h)
    together = overlap([*direct, *shared], cells)
    union = sorted(set(k for part in together for k in part))
    # Direct and shared groups have separate exposure rules. For the union
    # we require compatibility of the entire common-address group under both
    # protected readers, even if the originating signs disagree elsewhere.
    arms = dict(old=accepted([], symbols, 0), shared=accepted(shared, symbols, 32),
                direct=accepted(direct, symbols, 64), agreed=accepted(together, symbols, 96),
                combined=accepted(together, symbols, 3))
    require(all(symbols[i] & 12 for i in union), "unwitnessed proposal")
    for answer in arms.values():
        upgraded = [*role["original"], *role["held"], *(cells[k][:4] for k in answer["extra"])]
        values(upgraded)
    return dict(role, groups=dict(shared=shared, direct=direct, combined=together), arms=arms)

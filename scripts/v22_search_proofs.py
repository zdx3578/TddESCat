"""Reconstruct finite observations directly from paid frames. No search engine imports."""
from itertools import combinations

from scripts.v22_operational import require, digest


def canonical(rows):
    ids = {}
    return [ids.setdefault(v, len(ids) + 1) for v in rows]


def project(word, fields):
    return tuple(tuple(v[j-1] for j in fields) for v in word) if fields else ()


def minima(old, shared, raw, width):
    """All shortest faithful products, including the empty product and unknowns."""
    n = len(old)
    require(n and len(raw) == n and (shared is None or len(shared) == n)
            and type(width) is int and width > 0, "unaligned observations")
    if shared is None:
        shared = [0]*n
    if any(x is None for col in (old, shared, raw) for x in col):
        return None
    terms = {}
    for parent, reuse, word in zip(old, shared, raw, strict=True):
        if any(item is None or any(v is None for v in item) for item in word):
            return None
        require(all(len(item) == width for item in word), "changed arity")
        key = (parent, word)
        if terms.setdefault(key, reuse) != reuse:
            return []
    for size in range(width+1):
        answer = []
        for fields in combinations(range(1, width+1), size):
            keys = set()
            for (parent, word), reuse in terms.items():
                key = parent, reuse, project(word, fields)
                if key in keys:
                    break
                keys.add(key)
            else:
                answer.append(list(fields))
        if answer:
            return answer
    return []


def collision(old, shared, raw, fields):
    seen = {}
    for i, (parent, reuse, word) in enumerate(zip(old, shared, raw, strict=True), 1):
        first = seen.setdefault((parent, reuse, project(word, fields)), i)
        if raw[first-1] != word:
            return [first, i]
    return []


def check_proof(row, old, shared, raw, width, *, domain=None):
    shortest = minima(old, shared, raw, width)
    require(shortest and row["status"] == "ready" and [g["fields"] for g in row["good"]] == shortest,
            "missing or inflated minima")
    if domain is not None:
        require(row["domain"] == domain, "changed search domain")
    terms = zip(old, raw, strict=True)
    image = digest(canonical(terms))
    used = set()
    for item in row["good"]:
        fields = item["fields"]
        ports = ["parent"] + ([] if shared is None else ["shared"])
        steps = []
        for j in fields:
            ports.append(f"projection_{j}")
            steps.append(dict(role=ports[-1], inputs=["streams", "size"], version=1))
        steps.append(dict(role="image", inputs=ports, version=1))
        require(item == dict(fields=fields, steps=steps, image=image), "invalid DAG or changed factor")
    for item in row["conflicts"]:
        i, j = item["witness"]
        fs = item["fields"]
        require(1 <= i < j <= len(old) and old[i-1] == old[j-1]
                and (shared is None or shared[i-1] == shared[j-1])
                and raw[i-1] != raw[j-1] and fs == sorted(set(fs))
                and all(type(k) is int and 1 <= k <= width for k in fs)
                and tuple(fs) not in used and project(raw[i-1], fs) == project(raw[j-1], fs),
                "unbound structural counterexample")
        used.add(tuple(fs))
        require(item["split"] == [k for k in range(1, width+1) if project(raw[i-1], [k]) != project(raw[j-1], [k])],
                "changed counterexample coordinates")
    require((not shortest[0]) == (not used) and (not used or () in used), "lost root counterexample")
    return shortest


class PublicBlocks:
    """A per-occurrence original. Numeric names are derived independently by first appearance."""

    def __init__(self):
        self.reads = []
        self.words = {}
        self.history = []
        self.labels = []
        self.plans = []
        self.method = None

    def start(self, anchor, n):
        self.reads = [anchor]
        self.words = {}
        self.labels = [1]*n
        self.history = [()]
        self.plans = []
        self.method = None

    def extend(self, sample):
        require(sample.before == self.reads[-1] and sample.event not in self.reads, "unbound observation")
        for i in sorted(sample.words):
            self.words.setdefault(sample.words[i], len(self.words)+1)
        raw = [sample.words.get(i, ()) for i in range(1, len(self.labels)+1)]
        actual = [self.words.get(w, 0) for w in raw]
        old = self.labels
        self.labels = canonical(zip(old, actual, strict=True))
        groups = []
        self.reads.append(sample.event)
        for i, k in enumerate(self.labels, 1):
            if k > len(groups):
                groups.append([[], self.history[old[i-1]-1]+(actual[i-1],)])
            groups[k-1][0].append(i)
        self.history = [r[1] for r in groups]
        paid = [sample.edits.get(i, 0) for i in range(1, len(old)+1)]
        consumed = [[i, actual[i-1], sample.words[i]] for i in sorted(sample.words)]
        return old, raw, paid, groups, consumed

    def align(self, samples, anchor, n):
        requested = [anchor] + [s.event for s in samples]
        if self.reads != requested[:len(self.reads)] or not self.reads:
            self.start(anchor, n)
        require(n == len(self.labels), "changed original extent")
        for sample in samples[len(self.reads)-1:]:
            self.extend(sample)
            self.plans = []
            self.method = None
        require(requested == self.reads, "missing interval")

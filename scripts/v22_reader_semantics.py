"""Check M2 obligations directly against the public sequence, independently of its edit cache.

The new input is opened only after matching the historical roles and trying
withdrawals. The observer owns its own prefix. No sampled role is ever used
as a substitute for a missing group, frame or historical value.
"""
from collections import Counter, defaultdict
from hashlib import sha256

import numpy as np

from scripts.v22_generated_reads import Prefix, Sample
from scripts.v22_operational import action, digest, require


def pixels(frame):
    a = np.asarray(frame)
    require(a.ndim == 2 and min(a.shape) > 0 and a.dtype.kind in "iu" and a.min() >= 0 and a.max() <= 15,
            "invalid public colour array")
    return a.astype(np.uint8, copy=False)


def adjacent(event, before, command, frame, frames):
    """Reconstruct each ordered change with a vectorized time derivative.

    Input and output positions alone cannot distinguish a returning colour.
    Arranging the trace by position first also independently checks ordering.
    """
    prior = pixels(frame)
    require(len(frames) and event != before, "missing independent reader history")
    images = [prior, *(pixels(f) for f in frames)]
    require(all(s.shape == prior.shape for s in images), "changed reader domain")
    values = np.stack(images).reshape(len(images), -1).T
    positions, times = np.nonzero(np.diff(values, axis=1))
    by_site = defaultdict(list)
    for k, t, a, b in zip(positions.tolist(), times.tolist(), values[positions, times].tolist(),
                          values[positions, times+1].tolist(), strict=True):
        by_site[k+1].append((t+1, a, b))
    net = {i: (edges[0][1] << 8) | edges[-1][2] for i, edges in by_site.items()
           if edges[0][1] != edges[-1][2]}
    require(len(net) == int(np.count_nonzero(prior != images[-1])), "broken path projection")
    return Sample(event, before, command, prior.ravel(), [a.ravel() for a in images[1:]],
                  {k: tuple(edges) for k, edges in by_site.items()}, net)


def effects(sample, result, width):
    """Use unmerged per-position transitions as the sole source of candidate membership."""
    classes = defaultdict(list)
    forgotten = []
    for site, edges in sample.words.items():
        y, x = divmod(site-1, width)
        classes[edges].append([x, y])
        start, stop = edges[0][1], edges[-1][2]
        forgotten.extend([x, y, t, value, stop] for t, _, value in edges if value != start and value != stop)
    require(forgotten == result["omissions"], "unreported intermediate colour")
    groups = [(word, cells) for word, cells in classes.items() if len(cells) > 1]
    require(len(result["candidates"]) == len(groups), "missing or duplicated observed group")
    members = 0
    for (word, coords), item in zip(groups, result["candidates"], strict=True):
        palette = list(dict.fromkeys([word[0][1]]+[b for _, _, b in word]))
        require(item["members"] == coords and item["word"] == list(map(list, word)) and
                item["identity"] is item["control"] is False and
                item["trace"] == dict(phases=[t for t, _, _ in word], start=word[0][1], stop=word[-1][2],
                                      colors=palette, occurrences=len(coords)*len(word)),
                "wrong order, authority or member of a real change")
        members += len(coords)
    return dict(phase_slots=len(sample.windows)*sample.prior.size, changes=sum(map(len, sample.words.values())),
                net=len(sample.edits), returned=len(sample.words)-len(sample.edits), member_groups=len(groups),
                members=members, ungrouped=len(sample.words)-members, unprojected=len(forgotten))


def gates(prefix, row, values, claims=None):
    """Retest the antecedent on every old occurrence, including omissions."""
    sites = row["sites"]
    require(sites and len(values) == len(prefix.samples)
            and all(int(prefix.current[i-1]) == row["prior"] for i in sites), "incompatible reader prior")
    active = list(range(len(values)))
    seen = set()
    for lag, site, wanted in row["path"]:
        p = lag, site
        require(type(lag) is type(site) is type(wanted) is int and 0 <= lag <= len(prefix.samples)
                and (lag or site >= 0) and site <= prefix.current.size and wanted >= 0 and p not in seen,
                "late, invalid or repeated reader port")
        column = prefix.column(p)
        require(column[-1] == wanted, "false current antecedent")
        if claims is not None:
            root = row["causes"][len(seen)]
            claim = claims.get(root)
            require(claim and active, "missing original reader cause")
            i = active[0]
            j = next((k for k in active if values[k] != values[i]), None)
            require(j is not None and column[i] >= 0 and column[j] >= 0 and column[i] != column[j]
                    and claim["conflict"] == [prefix.samples[i].event, prefix.samples[j].event]
                    and claim["added"] == list(p) and claim["values"] == [column[i], column[j]]
                    and claim["old"] == [test[:2] for test in row["path"][:len(seen)]]
                    and claim["answers"] == [list(divmod(values[k], 256)) if values[k] else [-1, -1]
                                             for k in (i, j)], "cause does not separate its historical obstruction")
        smaller = [i for i in active if column[i] == wanted]
        require(len(smaller) < len(active), "criterion with no actual conflict")
        active = smaller
        seen.add(p)
    require([i+1 for i in active] == row["support"], "omitted or substituted support")
    if row["status"] != "known":
        require(row["value"] is None, "uncertain support paid a value")
        return active
    answers = {values[i] for i in active}
    require(len(answers) == 1, "claimed a nonfunctional historical fibre")
    code, = answers
    if code:
        require((row["prior"], row["value"]) == divmod(code, 256), "unearned member transition")
    else:
        require(row["value"] == row["prior"], "silent position treated as an edit")
    return active


def reduced(prefix, row, values, active):
    """A short proof must keep every active row and exclude every actual opposite answer.

    An omitted measurement does not separate two replies. For a claimed
    minimal key the recorded witness must meet just the erased guard.
    """
    proof = row["conditions"]
    require(proof and proof["status"] in ("complete", "factored") and proof["keys"] and
            len(proof["keys"]) == len(proof["witnesses"]), "missing measured antecedent")
    negatives = {i+1 for i, code in enumerate(values) if code != values[active[0]]}
    supports = {}
    terms = 0
    for key, witnesses in zip(proof["keys"], proof["witnesses"], strict=True):
        require(sorted(set(key)) == key and key == [k for k, _ in witnesses], "repeated or missing condition")
        for k in key:
            if k in supports:
                continue
            require(1 <= k <= len(proof["guards"]), "foreign condition")
            lag, pos, expected = proof["guards"][k-1]
            require(type(lag) is type(pos) is type(expected) is int and 0 <= lag <= len(prefix.samples)
                    and (lag or pos >= 0) and pos <= prefix.current.size and expected >= 0,
                    "unsafe reduced port")
            column = prefix.column((lag, pos))
            require(column[-1] == expected and all(column[i] == expected for i in active),
                    "reduction lost an original supporting occurrence")
            supports[k] = {i for i in negatives if column[i-1] >= 0 and column[i-1] != expected}
        require(not negatives.difference(*(supports[k] for k in key)), "surviving contrary observation")
        for k, old in witnesses:
            require(old in supports[k] and not any(old in supports[j] for j in key if j != k),
                    "not a single-term opposition")
        terms += len(key)
    return dict(required_terms=terms, opponents=len(negatives), effective_inputs=len(supports))


def phase_roles(prefix, members, issued):
    """Regroup literal words first. Derive the requested positions only on an applicable class."""
    grouped = defaultdict(list)
    for site in sorted(members):
        grouped[tuple(members[site])].append(site)
    records = []
    for signature, sites in grouped.items():
        current = int(prefix.current[sites[0]-1])
        if not any(len(w) > 1 and w[0][1] == current for _, w in signature):
            continue
        require(all(prefix.current[i-1] == current for i in sites), "mixed phase antecedent")
        words = [0]*len(prefix.samples)
        for i, word in signature:
            words[i] = word
        status, _, active, _, _ = prefix.query(words)
        if status != "known":
            continue
        selected = words[active[0]]
        if not selected or selected[0][1] != current:
            continue
        locations = [[(i-1) % prefix.width, (i-1)//prefix.width] for i in sites]
        refs = sorted(prefix.samples[i].event for i in active)
        for t, _, value in selected:
            if value != selected[-1][2]:
                records.append(dict(id=digest([sites, t, current, value]), phase=t, members=locations,
                                    prior=current, value=value, sources=refs))
    require(records == issued, "absent, duplicate or ungrounded phase obligation")
    return len(records)


def grounded_value(prefix, row, values, query):
    """Recheck whether alternate measured readings actually cover every disagreement."""
    status, path, active, steps, _ = query
    if status != "known":
        return None
    code = values[active[0]]
    if code and code >> 8 != row["prior"]:
        return None
    dissent = {i for i, value in enumerate(values) if value != code}
    ports = dict.fromkeys((a, b) for a, b, _ in path)
    for *_, tied in steps:
        ports.update(dict.fromkeys(tied))
    for p in ports:
        if not dissent:
            break
        col = prefix.column(p)
        if col[-1] < 0 or any(col[i] != col[-1] for i in active):
            continue
        dissent = {i for i in dissent if col[i] < 0 or col[i] == col[-1]}
    if dissent:
        return None
    return code % 256 if code else row["prior"]


def restore(prefix, row, values, retired):
    trial, rows, dropped = prefix.rebound_query(values, row["sites"], retired)
    roots = [item["id"] for item in rows]
    require(roots == row["causes"] and dropped == row.get("withdrawn", [])
            and not set(roots).intersection(retired) and set(dropped).issubset(retired)
            and trial[1] == row["path"] and [i+1 for i in trial[2]] == row["support"]
            and grounded_value(prefix, row, values, trial) == row["value"], "failed conditional restoration")
    return roots


def challenge(prefix, row, values, retired, index=0):
    """Withdraw one program in a shadow branch. The original index must still reproduce its answer."""
    target = row["causes"][index]
    masked = set(retired) | {target}
    q, alternatives, lost = prefix.rebound_query(values, row["sites"], masked)
    selected = [a["id"] for a in alternatives]
    require(target in lost and not set(selected).intersection(masked), "withdrawn program still consumed")
    value = grounded_value(prefix, row, values, q)
    effect = "lost" if value is None else "retained" if value == row["value"] else "changed"
    return dict(removed=target, recovered=restore(prefix, row, values, retired), selected=selected,
                old=row["value"], value=value, effect=effect, status=q[0],
                support_changed=row["support"] != [i+1 for i in q[2]])


class ReaderSemantics:
    def __init__(self):
        self.samples, self.index, self.challenged = [], defaultdict(list), set()
        self.words = defaultdict(list)

    def reset(self):
        self.samples.clear()
        self.index.clear()
        self.words.clear()
        self.challenged.clear()

    def append(self, sample):
        if self.samples:
            require(self.samples[-1].event == sample.before and
                    np.array_equal(self.samples[-1].windows[-1], sample.prior), "gap in the raw reader prefix")
        self.samples.append(sample)
        for site, word in sample.words.items():
            self.words[site].append((len(self.samples)-1, word))
        for site, code in sample.edits.items():
            self.index[site].append((len(self.samples)-1, code))

    def restrict(self, domain):
        if "events" not in domain or domain.get("stamp", {}).get("locked"):
            return 0
        allowed = set(domain["events"])
        cut = max((i+1 for i, s in enumerate(self.samples) if s.event not in allowed), default=0)
        if cut:
            suffix = self.samples[cut:]
            self.reset()
            for sample in suffix:
                self.append(sample)
        return cut

    def issue(self, prior, command, before, plan, retired):
        prefix = Prefix(self.samples, prior, command)
        reads = [s.before for s in self.samples]+[before]
        require(plan["anchor"] == reads[0] and plan["reads"] == reads and plan["before"] == before
                and plan["command"] == command and plan["extent"] == list(prior.shape)
                and reads[-1] not in reads[:-1] and not set(reads).intersection(retired)
                and plan["image"] == sha256(prior.tobytes(order="F")).hexdigest()
                and plan["seal"] == digest({k: v for k, v in plan.items() if k != "seal"}),
                "unsafe or incomplete semantic prefix")
        if self.samples:
            require(self.samples[-1].event == before and np.array_equal(self.samples[-1].windows[-1], prior.ravel()),
                    "wrong buyer of a prefix")
        groups = defaultdict(list)
        for site in sorted(self.index):
            groups[tuple(self.index[site])].append(site)
        require(len(groups) == len(plan["rows"]) and len(self.index)+plan["untouched"] == prior.size,
                "missing occurrence class")
        counts = Counter(roles=len(groups), touched=len(self.index), unchanged=plan["untouched"])
        counts["phase_roles"] = phase_roles(prefix, self.words, plan["phases"])
        claims = {r["id"]: r for r in plan["repairs"]}
        require([k for row in plan["rows"] for k in row["causes"]] == [r["id"] for r in plan["repairs"]],
                "disconnected change or reader")
        proof, examples = [], {}
        for ordinal, ((history, sites), row) in enumerate(zip(groups.items(), plan["rows"], strict=True), 1):
            require(sites == row["sites"], "omitted or foreign occurrence in an antecedent")
            values = [0]*len(self.samples)
            for i, code in history:
                values[i] = code
            require(len(row["causes"]) == len(row["path"]) and not set(row["causes"]).intersection(retired)
                    and set(row.get("withdrawn", ())).issubset(retired), "inactive reader cause or invented withdrawal")
            active = gates(prefix, row, values, claims)
            counts.update(ports=len(row["path"]), supports=len(active), eligible_roles=int(row["status"] == "known"))
            if row.get("withdrawn"):
                restore(prefix, row, values, retired)
                counts["actual_withdrawals"] += len(row["withdrawn"])
            if row["status"] != "known":
                counts["unanswered"] += len(sites)
                continue
            counts.update(reduced(prefix, row, values, active))
            for index, root in enumerate(row["causes"]):
                if root in self.challenged:
                    counts["previously_tested"] += 1
                    continue
                result = challenge(prefix, row, values, retired, index)
                self.challenged.add(root)
                effect = result["effect"]
                counts["withdrawals"] += 1
                counts["branch_"+effect] += 1
                counts["different_support"] += int(result["support_changed"])
                proof.append([ordinal, result])
                if effect not in examples:
                    examples[effect] = dict(result, first_member=sites[0], members=len(sites), role=ordinal)
        return dict(counts=counts, branches=digest(proof), examples=examples)

    def check(self, event, decision, check, prior, data, boundary, *, retired=()):
        """Read-only inputs. The internal independent prefix advances once per actual action."""
        before, ref = event["before_ref"], event["event_id"]
        command = list(action(event["action"]))
        request, answer = decision.get("generated_reads"), check.get("generated_reads")
        frame = pixels(prior["frame"][-1])
        if not 1 <= command[0] <= 6 or "isolated_probe" in decision:
            require(request is None and answer is None, "unearned isolated reader")
            if boundary == "isolated_probe" and 1 <= command[0] <= 6:
                self.append(adjacent(ref, before, command, frame, data["frame"]))
            else:
                self.reset()
            return None
        require(request and answer and answer["event"] == ref and answer["source"] == request["seal"],
                "missing or detached reader obligations")
        removed = self.restrict(decision.get("operational_domain") or {})
        review = self.issue(frame, command, before, request, set(retired))
        review.update(version=1, seal=request["seal"], event=ref, before=before, boundary=boundary)
        review["counts"]["cut_prefix"] = removed
        if boundary != "continuous":
            require(not answer["candidates"] and not answer["omissions"], "unobservable candidate")
            self.reset()
        else:
            sample = adjacent(ref, before, command, frame, data["frame"])
            review["counts"].update(effects(sample, answer, frame.shape[1]))
            self.append(sample)
        return review

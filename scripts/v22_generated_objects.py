"""Rebuild complete ordered transfer obligations independently from public samples."""
from collections import Counter, defaultdict

import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_operational import action, digest, legal, require


def groups(samples, current, command):
    counts = dict(matched=0, same=0, unrestored=0, eligible=0)
    found = {}
    for i, sample in enumerate(samples, 1):
        if sample.command != command:
            continue
        counts["matched"] += 1
        words = defaultdict(list)
        for site, word in sorted(sample.words.items()):
            words[word].append(site)
        delta = np.flatnonzero(current != sample.prior)
        for word, sites in words.items():
            if len(sites) < 2:
                continue
            if not delta.size:
                counts["same"] += 1
                continue
            if any(current[p-1] != word[0][1] for p in sites):
                counts["unrestored"] += 1
                continue
            counts["eligible"] += 1
            key = word, tuple(sites)
            if key not in found:
                found[key] = dict(members=sites, word=list(map(list, word)), sources=[], outside=[])
            found[key]["sources"].append(i)
            p = int(delta[0])
            found[key]["outside"].append([p+1, int(sample.prior[p]), int(current[p])])
    return counts, list(found.values())


def bindings(read):
    role = {}
    for j, r in enumerate(read["rows"], 1):
        for p in r["sites"]:
            require(p not in role, "duplicate object assignment")
            role[p] = j
    return role


def bind(row, read, role, samples, current):
    links = sorted({role.get(p, 0) for p in row["members"]})
    supports = set(row["sources"])
    for k in links:
        r = read["rows"][k-1] if k else None
        if not r or r["status"] != "known" or r["value"] != row["word"][-1][2]:
            supports.clear()
            break
        supports.intersection_update(r["support"])
    guards = []
    aliases = 0
    if supports:
        for k in links:
            conditions = read["rows"][k-1]["conditions"]
            for j, other in conditions["witnesses"][0]:
                lag, p, value = conditions["guards"][j-1]
                if lag or p <= 0 or p in row["members"]:
                    continue
                forced = ([j] in conditions["clauses"] if conditions["status"] == "factored" else
                          all(j in key for key in conditions["keys"]))
                if not forced or len(conditions["aliases"][j-1]) > 1:
                    aliases += 1
                else:
                    require(current[p-1] == value != samples[other-1].prior[p-1],
                            "misbound external condition")
                    guards.append([k, j, p, value, other])
    return dict(row, roles=links, bound=sorted(supports), guards=guards, aliases=aliases)


def runs(changed):
    out = []
    for p in sorted(changed):
        if out and out[-1][1] == p-1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


def project(samples, current, read, invalid):
    counts, rows = groups(samples, current, read["command"])
    roles = bindings(read)
    calls = [bind(row, read, roles, samples, current) for row in rows]
    words = defaultdict(set)
    domains = []
    for row in calls:
        if row["bound"]:
            tests = sorted({tuple(g[2:4]) for g in row["guards"]})
            key = [read["anchor"], read["command"], row["members"], row["word"], tests]
            if "generated-object/path/"+digest(key) in invalid:
                continue
            path = tuple(map(tuple, row["word"]))
            for p in row["members"]:
                words[p].add(path)
    masks = {}
    for row in calls:
        if not row["bound"]:
            row.update(status="unbound")
            continue
        tests = sorted({tuple(g[2:4]) for g in row["guards"]})
        key = [read["anchor"], read["command"], row["members"], row["word"], tests]
        path = "generated-object/path/"+digest(key)
        if path not in invalid and any(len(words[p]) != 1 for p in row["members"]):
            row.update(status="ambiguous")
            continue
        support = tuple(row["bound"])
        if support not in masks:
            changed = set().union(*(samples[i-1].words for i in support))
            mask = runs(changed)
            if mask not in domains:
                domains.append(mask)
            masks[support] = domains.index(mask)+1
        domain = masks[support]
        hold = "generated-object/hold/"+digest([path, domains[domain-1]])
        row.update(path=path, hold=hold, preserve=hold not in invalid and domains[domain-1] != [[1, current.size]],
                   domain=domain,
                   status="withdrawn" if path in invalid else "issued")
    body = dict(version=1, before=read["before"], command=read["command"], source=read["seal"],
                counts=counts, calls=calls, domains=domains, identity=False, control=False)
    return dict(body, seal=digest(body))


def terminal(read, roles, row, final):
    missing = 0
    wrong = []
    correct = {}
    exchange = None
    for p in row["members"]:
        r = read["rows"][roles[p]-1] if p in roles else None
        if not r or r["status"] != "known":
            missing += 1
        elif final[p-1] != r["value"]:
            wrong.append(p)
        else:
            if correct and exchange is None:
                first = next(iter(correct))
                if correct[first] != r["value"]:
                    exchange = [first, p]
            correct[p] = r["value"]
    status = "refuted" if wrong else "unknown" if missing else "supported"
    return dict(correct=len(correct), missing=missing, exchange=exchange, wrong=wrong, status=status)


def settle(plan, read, sample, ref, boundary, invalid):
    rows = []
    if boundary == "continuous":
        roles = bindings(read)
        damage = {}
        for row in plan["calls"]:
            result = terminal(read, roles, row, sample.windows[-1])
            outside = len(set(sample.words).difference(row["members"]))
            process = preservation = None
            if row["status"] == "issued":
                seen = tuple(tuple(t) for t in row["word"] if t[0] <= len(sample.windows))
                wrong = [p for p in row["members"] if sample.words.get(p, ()) != seen]
                missing = len(row["members"])-len(wrong) if len(seen) < len(row["word"]) else 0
                status = "refuted" if wrong else "unknown" if missing else "supported"
                if wrong:
                    invalid.add(row["path"])
                process = dict(wrong=wrong, missing=missing, status=status,
                               id="generated-object/use/"+digest([plan["seal"], row["path"], ref]))
            if row.get("preserve"):
                k = row["domain"]
                if k not in damage:
                    opened = {p for a, b in plan["domains"][k-1] for p in range(a, b+1)}
                    damage[k] = sorted(set(sample.words).difference(opened))
                if damage[k]:
                    invalid.add(row["hold"])
                preservation = dict(status="refuted" if damage[k] else "supported", wrong=damage[k],
                                    id="generated-object/use/"+digest([plan["seal"], row["hold"], ref]))
            rows.append(dict(terminal=result, process=process, preservation=preservation, outside=outside))
    return dict(event=ref, status="settled" if boundary == "continuous" else boundary,
                source=plan["seal"], verdicts=rows)


def counts(plan, result, size):
    counter = Counter(plan["counts"])
    counter["groups"] = len(plan["calls"])
    for row in plan["calls"]:
        counter[row["status"]] += 1
        counter["exterior"] += len(row["guards"])
        counter["replaceable"] += row["aliases"]
    if result["status"] != "settled":
        counter["boundary"] = len(plan["calls"])
    else:
        for q, verdict in zip(plan["calls"], result["verdicts"], strict=True):
            for field in ("terminal", "process", "preservation"):
                v = verdict[field]
                if v is None:
                    continue
                counter[field+"_"+v["status"]] += 1
                cells = len(q["members"])
                if field == "preservation":
                    cells = size - sum(b-a+1 for a, b in plan["domains"][q["domain"]-1])
                counter[field+"_members"] += cells
                counter[field+"_wrong"] += len(v["wrong"])
                counter[field+"_missing"] += v.get("missing", 0)
            if verdict["terminal"]["status"] == "supported" and (verdict["process"] or {}).get("status") == "refuted":
                counter["terminal_only"] += 1
            if verdict["terminal"]["exchange"] is not None:
                counter["distinguished_roles"] += 1
    return dict(counter)


class GeneratedObjectAudit:
    """Call before GeneratedReadAudit.verify, using its still unextended sample prefix."""
    def __init__(self):
        self.seen = set()
        self.invalid = set()

    def reset(self):
        self.invalid.clear()

    def verify(self, samples, event, decision, check, prior, data, boundary):
        ref = event["event_id"]
        command = list(action(event["action"]))
        require(ref not in self.seen and event["completion"] == "confirmed", "duplicate or unpaid object review")
        if not 1 <= command[0] <= 6 or "isolated_probe" in decision:
            require("generated_objects" not in decision and "generated_objects" not in check,
                    "unissued object capability")
            self.seen.add(ref)
            return None
        read = decision["generated_reads"]
        frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
        require(read["before"] == event["before_ref"] and read["command"] == command
                and legal(command, frame, prior["available_actions"]), "unbound object command")
        domain = decision.get("operational_domain") or {}
        if "events" in domain and not domain.get("stamp", {}).get("locked"):
            authorized = set(domain["events"])
            lost = max((j+1 for j, r in enumerate(samples) if r.event not in authorized), default=0)
            samples = samples[lost:]
        require([s.before for s in samples]+[read["before"]] == read["reads"], "inconsistent object prefix")
        prediction = project(samples, frame.ravel(), read, self.invalid)
        require(digest(prediction) == digest(decision.get("generated_objects")),
                "changed complete object obligation")
        sample = None
        if boundary == "continuous":
            sample = original(event, command, frame.ravel(), [np.asarray(f).ravel() for f in data["frame"]])
        invalid = self.invalid.copy()
        expected = settle(prediction, read, sample, ref, boundary, invalid)
        require(digest(expected) == digest(check.get("generated_objects")), "changed object settlement")
        self.seen.add(ref)
        self.invalid = invalid
        return counts(prediction, expected, frame.size)

"""Derive the last changed neighbours from raw images, with one verdict per whole cohort."""
from collections import Counter, defaultdict
from hashlib import sha256

from scripts.v20_target_audit import require
from scripts.v21_scoped_claims import digest, receipt_root
from tests.bench.v14_numeric_process import components


def geometry(saved, current):
    """Walk complete current components outwards, independent of the changed-pixel index."""
    w, h = len(current[0]), len(current)
    groups = components(current)
    owners = {p: i for i, (_, cells) in enumerate(groups) for p in cells}
    cohorts, blocked = defaultdict(list), set()
    for ink, cells in groups:
        if len(cells) < 2 or any(saved[y][x] != ink for x, y in cells):
            continue
        xs, ys = zip(*cells)
        a, b = max(xs)-min(xs)+1, max(ys)-min(ys)+1
        form = 2 if min(a, b) == 1 else 3 if a*b == len(cells) else 4
        support = form + 4 * (2*len(cells) > w*h)
        edge = min(xs) == 0 or min(ys) == 0 or max(xs) == w-1 or max(ys) == h-1
        contacts, links, destinations = set(), [], defaultdict(set)
        for x, y in cells:
            for v, u in ((y, x-1), (y, x+1), (y-1, x), (y+1, x)):
                if (u, v) in cells or (u, v) not in owners:
                    continue
                contacts.add(owners[u, v])
                if saved[v][u] == ink:
                    links.append([v*w+u, y*w+x, current[v][u]])
                    destinations[y*w+x].add(current[v][u])
        profile = (support, 1+min(3, len(contacts))+4*edge)
        parent = min(y*w+x for x, y in cells)
        if any(len(values) > 1 for values in destinations.values()) or len(destinations) == len(cells):
            blocked.add(profile)
        cohorts[profile].append(dict(parent=parent, size=len(cells), ink=ink, links=sorted(links),
                                     selected=len(destinations)))
    eligible, ambiguous = [], 0
    for profile, roles in sorted(cohorts.items()):
        if {bool(row["links"]) for row in roles} != {True, False}:
            continue
        if profile in blocked:
            ambiguous += 1
        else:
            eligible.append(dict(profile=list(profile), roles=sorted(roles, key=lambda r: r["parent"])))
    return eligible, ambiguous


def binding(obs):
    frame = obs["frame"][-1]
    return dict(game=obs["game_id"], level=obs["levels_completed"], shape=[len(frame), len(frame[0])],
                available=sorted(obs["available_actions"]))


def screen(obs):
    original = bytes(color for column in zip(*obs["frame"][-1], strict=True) for color in column)
    return digest(dict(guid=obs["guid"], domain=binding(obs), frame=sha256(original).hexdigest()))


def reads(forecast):
    if not forecast:
        return []
    return sorted({forecast["before"], forecast["previous"],
                   *(k for r in forecast["readings"] if r["proof"] for k in r["proof"]["events"])})


def score(row, supports, after):
    width = len(after[0])
    results = []
    partial = False
    for r in row["roles"]:
        pigment, pixels = supports[r["parent"]]
        require(r["size"] == len(pixels) and pigment == r["ink"], "changed frontier role")
        expected = {y*width+x: pigment for x, y in pixels}
        for _, dest, color in r["links"]:
            require(dest in expected, "frontier crossed its input")
            expected[dest] = color
        changed = sum(after[y][x] != pigment for x, y in pixels)
        partial |= 0 < changed < len(pixels)
        wrong = sum(after[y][x] != expected[y*width+x] for x, y in pixels)
        results.append(dict(parent=r["parent"], changed=changed, wrong=wrong))
    return dict(misses=sum(v["wrong"] for v in results), hold_errors=sum(v["changed"] for v in results),
                split=partial and any(not v["changed"] for v in results), results=results)


class FrontierAudit:
    def __init__(self):
        self.previous = self.epoch = self.start = self.screen = None
        self.prepared = []
        self.examples = defaultdict(list)
        self.refuted = set()
        self.groups = {}
        self.stats = Counter()

    def predict(self, prior, before, action, isolated=False):
        prev = prior["action_input"]["id"]
        if (isolated or action["id"] not in range(1, 6) or prev not in range(1, 7)
                or prior["state"] != "NOT_FINISHED" or self.previous != before or not self.prepared):
            return None
        require(screen(prior) == self.screen, "frontier screen changed")
        port = "same_port" if action["id"] == prev else "point" if prev == 6 else "other_button"
        domain = digest(dict(epoch=self.epoch, guid=prior["guid"], visible=binding(prior), port=port))

        def order(r):
            groups = r["groups"]
            return (None in groups, len(set(groups)) < 3, bool({self.start, before}.intersection(r["events"])),
                    r["sequence"], r["id"])

        readings = []
        for cohort in self.prepared:
            definition = digest(["adjacent-replacement/v1", domain, cohort["profile"]])
            mode, proof = "probe", None
            if definition in self.refuted:
                mode = "retired"
            elif definition in self.examples:
                mode, proof = "prediction", min(self.examples[definition], key=order)
            reader = digest([definition, self.start, before, action, cohort, proof])
            readings.append(dict(reader=reader, definition=definition, mode=mode, proof=proof, **cohort))
        return dict(previous=self.start, before=before, action=action, domain=domain, readings=readings)

    def settle(self, forecast, prior, after, event, group, isolated=False):
        root = receipt_root(event)
        ref, before = event["event_id"], event["before_ref"]
        echo = after["action_input"]
        action = {"id": echo["id"]}
        if echo["id"] == 6:
            action.update({k: echo["data"][k] for k in ("x", "y")})
        require(ref not in self.groups and ref != before and event["action"] == action,
                "repeated or unrelated frontier payment")
        self.groups[ref] = group
        frame, outcome = prior["frame"][-1], after["frame"][-1]
        continuous = (not isolated and event["action"]["id"] in range(1, 7)
                      and prior["action_input"]["id"] != 7 and after.get("full_reset") is not True
                      and all(prior[k] == after[k] for k in ("game_id", "guid", "levels_completed"))
                      and prior["state"] == after["state"] == "NOT_FINISHED"
                      and all(len(f) == len(frame) and all(len(row) == len(frame[0]) for row in f)
                              for f in after["frame"]))
        if self.previous != before or prior["action_input"]["id"] == 0:
            self.epoch = before
        if not continuous:
            self.epoch = ref
        readable = continuous and ref == group
        answers = []
        if forecast:
            events = [forecast["previous"], before, ref]
            groups = [self.groups.get(e) for e in events]
            width = len(frame[0])
            supports = {min(y*width+x for x, y in pixels): (ink, pixels) for ink, pixels in components(frame)}
            for r in forecast["readings"]:
                check = score(r, supports, outcome) if readable else None
                result = "unread" if not check else "refuted" if check["misses"] else "supported"
                refs = groups + (r["proof"]["groups"] if r["proof"] else [])
                independence = ("missing_group" if None in refs else "shared_group" if len(set(refs)) < len(refs)
                                else "separate" if r["proof"] else "observation")
                learned = None
                if readable and r["mode"] != "retired":
                    key = r["definition"]
                    learned = dict(id="role-frontier/"+digest([root, key, result]), definition=key, events=events,
                                   groups=groups, sequence=event["sequence"])
                    if result == "supported":
                        require(check["split"], "role distinction missing")
                        self.examples[key].append(learned)
                    else:
                        self.refuted.add(key)
                answers.append(dict(reader=r["reader"], mode=r["mode"], result=result, independence=independence,
                                    check=check, learned=learned))
                self.stats[r["mode"]+"_"+result] += 1
                if r["mode"] == "prediction" and independence == "separate":
                    self.stats["separate_"+result] += 1
        self.prepared, ambiguous = geometry(frame, outcome) if readable else ([], 0)
        self.start, self.previous, self.screen = before, ref, screen(after)
        self.stats.update(receipts=1, readable=int(readable), ambiguous=ambiguous, opportunities=len(self.prepared))
        return dict(readable=readable, answers=answers, opportunities=len(self.prepared), ambiguous=ambiguous)

    def verify(self, decision, prediction, check, event, prior, after):
        isolated = "isolated_probe" in decision
        expected = self.predict(prior, event["before_ref"], event["action"], isolated)
        for record in (decision, (prediction or {}).get("predicted_values", {})):
            require(("frontier_forecast" in record) == bool(expected)
                    and digest(record.get("frontier_forecast")) == digest(expected), "changed frontier forecast")
        require(set(reads(expected)) <= set((prediction or {}).get("event_reads", ())), "missing frontier origin")
        payment = self.settle(expected, prior, after, event, check["coverage"]["confirmation_group"], isolated)
        require(digest(payment) == digest(check.get("role_frontiers")), "changed frontier observation")

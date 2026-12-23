"""Independent prequential scoring on the fixed public response alphabet."""
from collections import Counter, defaultdict
from fractions import Fraction
from math import gcd, lcm, log

from scripts.v20_target_audit import require
from scripts.v21_scoped_claims import digest, receipt_root
from tests.bench.v14_numeric_process import components


MODEL = "public-response/conditional-dirichlet/v1"


def check_response_budget(execution, session):
    v = session.get("exact_response_version", 0)
    require(type(v) is int and v in (0, 1), "Unknown response circuit protocol")
    if v:
        n = execution.get("max_ordinary_actions")
        require(type(n) is int and n > 0 and session.get("paid_check_version") == 1
                and session.get("unclaimed_version", 0) >= 9 and session.get("frozen") is False
                and execution.get("frozen_evaluation", False) is False,
                "Changed response circuit budget")


def click_role(frame, action):
    height, width = len(frame), len(frame[0])
    groups = components(frame)
    owner = {p: i for i, (_, region) in enumerate(groups) for p in region}
    loc = action["x"], action["y"]
    require(loc in owner, "Outside response domain")
    i = owner[loc]
    pixels = groups[i][1]
    xs, ys = zip(*pixels)
    dx, dy = max(xs)-min(xs)+1, max(ys)-min(ys)+1
    support = 2 if min(dx, dy) == 1 else 3 if len(pixels) == dx*dy else 4
    support += 4*(2*len(pixels) > width*height)
    boundary = min(xs) == 0 or min(ys) == 0 or max(xs) == width-1 or max(ys) == height-1
    adjacent = {owner[q] for x, y in pixels for q in ((x, y-1), (x, y+1), (x-1, y), (x+1, y))
                if q in owner and owner[q] != i}
    return (dict(parent=min(y*width+x for x, y in pixels), size=len(pixels),
                 support=1 if len(pixels) == 1 else support, contact=1+min(3, len(adjacent))+4*boundary), pixels)


def integers(values):
    multiple = lcm(*(v.denominator for v in values))
    raw = [int(multiple*v) for v in values]
    common = gcd(*raw)
    require(common and min(raw) > 0, "Nonpositive model weights")
    return [str(k//common) for k in raw]


def distribution(row, click):
    outcomes = [Fraction(2*v+1, 2*sum(row[:4])+4) for v in row[:4]]
    if click:
        p = Fraction(2*row[5]+1, 2*sum(row[4:])+2)
        outcomes[1:2] = [(1-p)*outcomes[1], p*outcomes[1]]
    require(sum(outcomes) == 1 and min(outcomes) > 0, "Incomplete response distribution")
    return outcomes


def project(probs, overlap):
    if len(probs) == 5 and overlap is None:
        return [probs[0], probs[1]+probs[2], *probs[3:]]
    return probs


def observations(prior, after, pixels):
    frame, frames = prior["frame"][-1], after["frame"]
    overlap = None
    if after["state"] == "GAME_OVER":
        label = 3
    elif after["levels_completed"] > prior["levels_completed"]:
        label = 2
    elif (all(prior[k] == after[k] for k in ("levels_completed", "available_actions", "state"))
          and all(p == frame for p in frames)):
        label = 0
    else:
        label = 1
        if (pixels and prior["levels_completed"] == after["levels_completed"]
                and all(len(f) == len(frame) and all(len(r) == len(frame[0]) for r in f) for f in frames)):
            overlap = any(f[y][x] != frame[y][x] for x, y in pixels for f in frames)
    return label, overlap


class ExactAudit:
    def __init__(self):
        self.epoch = self.previous = self.scope = self.version = self.last_screen = None
        self.seen = set()
        self.sequence = 0
        self.stats = Counter()
        self.loss = defaultdict(Counter)
        self.consumed = set()

    def bind(self, prior, before):
        if self.previous != before or prior["action_input"]["id"] == 0:
            self.epoch = before
        else:
            require(self.last_screen == digest(prior), "Detached response predecessor")
        frame = prior["frame"][-1]
        scope = digest([MODEL, self.epoch, prior["game_id"], prior["guid"],
                        prior["levels_completed"], [len(frame), len(frame[0])]])
        if scope != self.scope:
            self.scope = scope
            self.version = digest([scope, 0])
            self.weights = [Fraction(1, 3)]*3
            self.counts = defaultdict(lambda: [0]*6)
            self.roots = []
            self.reads = set()

    def prepare(self, prior, before, action, isolated=False):
        self.bind(prior, before)
        code = action["id"]
        if isolated or code not in range(1, 7) or prior["state"] != "NOT_FINISHED":
            return None
        require(code in prior["available_actions"], "Unavailable response command")
        prev = prior["action_input"]["id"]
        prev = prev if prev in range(1, 7) else 0
        role, pixels = click_role(prior["frame"][-1], action) if code == 6 else (None, None)
        context = dict(code=code, previous=prev, role=role)
        keys = [(1, 0, 0, 0, 0), (2, code, 0, 0, 0),
                (3, code, prev, role["support"] if role else 0, role["contact"] if role else 0)]
        rows = [self.counts[key].copy() for key in keys]
        laws = [distribution(row, code == 6) for row in rows]
        mixture = [sum(v*w for v, w in zip(column, self.weights, strict=True))
                   for column in zip(*laws, strict=True)]
        require(sum(mixture) == 1 and min(mixture) > 0, "Lost response mass")
        prediction = dict(model=MODEL, scope=self.scope, version=self.version, before=before, action=action,
                          context=context, samples=len(self.roots), previous=self.roots[-1] if self.roots else None,
                          weights=integers(self.weights), rows=rows, masses=integers(mixture))
        return dict(contract=dict(prediction=prediction, reads=sorted(self.reads | {before})),
                    keys=keys, laws=laws, mixture=mixture, pixels=pixels)

    def settle(self, ticket, prior, after, event, group, isolated=False):
        root = receipt_root(event)
        ref, before = event["event_id"], event["before_ref"]
        echo = after["action_input"]
        action = dict(id=echo["id"])
        if echo["id"] == 6:
            action.update({k: echo["data"][k] for k in ("x", "y")})
        require(ref not in self.seen and before != ref and self.sequence < event["sequence"]
                and event["action"] == action, "Repeated or unbound circuit receipt")
        fresh = self.prepare(prior, before, action, isolated)
        require(fresh == ticket, "Stale circuit contract")
        self.sequence, self.previous, self.last_screen = event["sequence"], ref, digest(after)
        self.seen.add(ref)
        forecast = ticket["contract"]["prediction"] if ticket else None
        if ticket and self.roots:
            self.stats["downstream_reads"] += 1
            self.consumed.add(self.version)
        if not ticket:
            status = "isolated"
        elif group is None:
            status = "unconfirmed"
        elif group != ref:
            status = "same_group"
        elif after.get("full_reset") is True or any(after[k] != prior[k] for k in ("game_id", "guid")):
            status = "boundary"
        else:
            status = "scored" if self.roots else "initial"
        self.stats["receipts"] += 1
        self.stats[status] += 1
        result = dict(status=status, group=group, source=digest(forecast))
        if status in ("initial", "scored"):
            click = action["id"] == 6
            label, overlap = observations(prior, after, ticket["pixels"])
            target = label if overlap is None else 1+int(overlap)
            atom = dict(scope=self.scope, event=ref, before=before, root=root, keys=ticket["keys"],
                        click=click, label=label, overlap=overlap)
            sample = "exact-response/"+digest(atom)
            result.update(id=sample, label=label, overlap=overlap)
            laws = [project(v, overlap) for v in ticket["laws"]]
            prob = project(ticket["mixture"], overlap)
            if status == "scored":
                self.stats["click"] += int(click)
                self.stats["overlap_observed"] += int(overlap is not None)
                self.stats["unread_change"] += int(click and label == 1 and overlap is None)
                flat = project(distribution([0]*6, click), overlap)
                self.score("response", target, [flat, *laws, prob])
                if click:
                    self.score("click", target, [flat, *laws, prob])
            posterior = [w*v[target]/prob[target] for w, v in zip(self.weights, laws, strict=True)]
            require(sum(posterior) == 1, "Broken posterior mass")
            self.stats["changed"] += int(posterior != self.weights)
            self.weights = posterior
            for k in ticket["keys"]:
                self.counts[k][label] += 1
                if overlap is not None:
                    self.counts[k][4+int(overlap)] += 1
            self.version = digest([self.version, sample, integers(posterior)])
            self.roots.append(ref)
            self.reads.update((before, ref))
        return dict(result, version=self.version, weights=integers(self.weights))

    def score(self, kind, target, laws):
        for name, p in zip(("flat", "pooled", "action", "context", "mixture"), laws, strict=True):
            score = self.loss[kind+"_"+name]
            score["n"] += 1
            score["log_loss"] -= log(float(p[target]))
            score["brier"] += sum((float(value)-(i == target))**2 for i, value in enumerate(p))

    def summary(self):
        return dict(stats=dict(self.stats, consumed_versions=len(self.consumed)), loss=dict(self.loss))

    def verify(self, session, decision, prediction, check, event, prior, response):
        version = session.get("exact_response_version", 0)
        active = decision.get("exact_response_version", 0)
        require(type(version) is int and type(active) is int and version == active and active in (0, 1),
                "Changed circuit version")
        values = (prediction or {}).get("predicted_values", {})
        if not version:
            require(all("exact_response" not in r for r in (decision, values, check)), "Unversioned response")
            return
        require(session.get("paid_check_version") == 1 and session.get("unclaimed_version", 0) >= 9
                and session["frozen"] is False, "Unpaid circuit input")
        isolated = "isolated_probe" in decision
        ticket = self.prepare(prior, event["before_ref"], event["action"], isolated)
        for record in (decision, values):
            require(("exact_response" in record) == bool(ticket)
                    and (not ticket or digest(record["exact_response"]) == digest(ticket["contract"]["prediction"])),
                    "Changed frozen response")
        if ticket:
            require(set(ticket["contract"]["reads"]) <= set((prediction or {}).get("event_reads", ())),
                    "Missing response input")
        settled = self.settle(ticket, prior, response, event, check["coverage"]["confirmation_group"], isolated)
        require(digest(check.get("exact_response")) == digest(settled), "Changed circuit settlement")

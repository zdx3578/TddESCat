"""Prefix-only checker for replacing one proposed preparation in the full round."""
from hashlib import sha256

from scripts.v21_motion_priority import priority_view
from scripts.v21_permutation_routes import replay
from scripts.v21_source_routes import command, domain
from scripts.v22_generated_routes import probe_for
from scripts.v22_operational import action, digest, require
from tests.bench.v14_program_process import compute_wire


def assignment(roles, groups):
    """Bipartite matching over confirmation classes. A repeated witness pays once."""
    owners, refs = {}, [None] * len(roles)

    def bind(i, used):
        for ref in sorted(set(roles[i])):
            group = groups.get(ref)
            if not group or group in used:
                continue
            used.add(group)
            if group not in owners or bind(owners[group], used):
                owners[group], refs[i] = i, ref
                return True
        return False

    return refs if roles and all(bind(i, set()) for i in range(len(roles))) else None


def protected(table, holds):
    need = {(x, y): v for x, y, v in holds}
    require(len(need) == len(holds), "repeated held position")
    known = set()
    for e in table.values():
        for x, y in e["members"]:
            if (x, y) in need:
                if any(a["value"] != need[x, y] for a in e["evidence"]):
                    return False
                if not e["phase"]:
                    known.add((x, y))
    return known == need.keys()


def assessment(e, frame):
    members = set(map(tuple, e["members"]))
    require(members and len(members) == len(e["members"]), "overlapping or empty terminal demand")
    n = sum(int(frame[y][x]) == e["value"] for x, y in members)
    return n, len(members)-n


def bound_row(before, offer, *, claimed=None):
    probe = probe_for(before, offer)
    c, x, y = offer["command"]
    require(1 <= c <= 6 and ((0 <= x <= 63 and 0 <= y <= 63) if c == 6 else x == y == -1),
            "invalid proposed command")
    target = dict(unit="controlled_contrast", target=offer["scope"])
    result = dict(source="effect_discrimination", reason="test_generated_route",
                  action=dict(id=c, x=x, y=y) if c == 6 else dict(id=c), question=probe["question"],
                  subject=[offer["scope"]], separation=0, control=False, contrast=True, unvisited=False,
                  information=0.0, unit=target["unit"], comparison_domain=target, ready=True,
                  comparison_scope=sha256(compute_wire(target)).hexdigest(), generated_probe=probe)
    require(claimed is None or digest(claimed) == digest(result), "altered ranking or generated offer")
    return result


def opportunity(selected, choice, offered, ranked, removed):
    if choice is None:
        return "unknown"
    if selected == choice:
        return "retained"
    if offered is None:
        return "withdrawal"
    if choice == offered and ranked and choice != removed:
        return "direct"
    return "indirect"


def ranking(arb, offers, previous, continued, *, saved=None):
    ready, active, revised = domain(arb, offers, previous, continued)
    return replay(revised, offers, ready, active, "actual", observed=saved, require_new_visit=saved is None)


def swap(decision, previous, continued, replacement):
    """Rebuild all eligible offers from the earlier paid service clock."""
    issue = decision["generated_route"]
    arb = decision["task_arbitration"]
    recorded = arb["source_replay"]
    contrast, = [item for item in recorded["contrasts"] if item["source"] == "generated_route"]
    offers = [p for p in arb["candidates"] if p["ready"]]
    old, = [p for p in offers if "generated_probe" in p]
    bound_row(issue["before"], issue["offer"], claimed=old)
    require(arb["service_vote_version"] == 1 and issue["offer"]["kind"] == "prepare",
            "not a live preparation round")
    actual = ranking(arb, offers, previous, continued, saved=recorded["actual"])
    require(actual == recorded["actual"] and actual["choice"] == command(arb["choice"])
            and actual["eligible"] == sorted(arb["ranking_ready"])
            and list(action(actual["choice"]["action"])) == issue["selected"], "unrestored original ballot")
    others = [p for p in offers if p is not old]
    removed = ranking(arb, others, previous, continued, saved=contrast["replay"])
    require(removed == contrast["replay"] and list(action(removed["choice"]["action"])) == issue["without"],
            "different deletion or counterfactual vote")
    new = replacement["row"]
    if new is None:
        require(replacement["offer"] is None, "missing replacement row")
        trial = removed
    else:
        bound_row(issue["before"], replacement["offer"], claimed=new)
        require(all(p["question"] != new["question"] for p in others), "aliased replacement")
        trial = actual if new == old else ranking(arb, [new if p is old else p for p in offers], previous, continued)
    chosen = trial["choice"]
    choice = list(action(chosen["action"])) if chosen else None
    ranked = bool(new and new["question"] in trial["eligible"])
    offered = list(action(new["action"])) if new else None
    status = opportunity(issue["selected"], choice, offered, ranked, issue["without"])
    return dict(choice=choice, question=chosen and chosen["question"], ranked=ranked, proposed=offered,
                status=status, original=issue["selected"], without=issue["without"],
                old_vote=digest(actual), deletion=digest(removed), new_vote=digest(trial),
                eligible=len(trial["eligible"]), changed_domain=actual["eligible"] != trial["eligible"],
                changed_question=None if not chosen else actual["choice"]["question"] != chosen["question"],
                authority=False, progress=None)


class OneRound:
    """Use Fairness' pre-payment scheduling hook, including all verified continuations."""
    def __init__(self, candidate, variants=()):
        self.candidate = candidate
        self.variants = variants
        self.verdict = None

    def observe(self, event, decision, prediction, previous, continued):
        require(self.verdict is None and prediction is None and event["before_ref"] == decision["before_ref"],
                "wrong service opportunity")
        prior = priority_view(previous, decision)
        self.verdict = swap(decision, prior, continued, self.candidate)
        for v in self.variants:
            v["vote"] = swap(decision, prior, continued, v["alternate"])
            if not v["exclude"]:
                require(v["vote"] == self.verdict, "failed to restore the whole ballot")

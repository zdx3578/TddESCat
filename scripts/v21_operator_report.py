"""Reopen frozen action effects alongside the native report.

Only an issued command can supply an outcome. A correct clock or a transient
return to the initial image is kept separate from a spatial change and from
level progress. Pixel counts refer to final frames on continuous receipts.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json

from scripts.v14_public_prefix import public_blob
from scripts.v20_control import checked_action_opportunities
from scripts.v20_target_audit import load, require
from scripts.v21_operator_monitor import calibration
from scripts.v21_operator_projection import projection_scores
from scripts.v21_operator_regulation import method_scores
from scripts.v21_permutation_plans import verify_plans
from scripts.v21_pulse_probes import verify_pulse_probes
from scripts.v21_response_operator import OperatorAudit
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_slot_probes import verify_slot_probes
from scripts.v21_slot_routes import observe_outcome, prior_routes


def command_label(action):
    if action["id"] == 6:
        return f'ACTION6:{action["x"]}:{action["y"]}'
    return f'ACTION{action["id"]}'


def support_bounds(grouped):
    """Partial identification conditional on the supplied groups in a fixed scope.

    Caller supplies one entry per source, containing only dispatched trials.
    An unobserved group contributes no denominator. Contradictions must be
    resolved before a single verdict can be assigned to the source.
    """
    counts = Counter()
    for trials in grouped.values():
        observed = set(trials)
        require(observed <= {"supported", "refuted", "unknown"}, "Unknown source verdict")
        if observed:
            decided = observed - {"unknown"}
            counts["conflict" if len(decided) == 2 else next(iter(decided), "unknown")] += 1
    n = counts.total()
    interval = None
    if n and not counts["conflict"]:
        interval = [counts["supported"]/n, (n-counts["refuted"])/n]
    return dict(groups=n, verdicts=counts, interval=interval)


def interventions(arb, action):
    comp = arb.get("comparison") or {}
    out = {}
    for k in ("operational_experiment", "common_experiment", "slot_experiment", "pulse_experiment", "permutation_experiment",
              "operator_experiment", "motion_experiment",
              "form_experiment", "placement_experiment"):
        entry = comp.get(k)
        if entry is None:
            continue
        old = entry["without"]["action"]
        require(arb["choice"]["action"] == action and entry["changed_command"] is (old != action),
                "Detached action comparison")
        out[k] = dict(without=command_label(old), changed=old != action, unissued_effect=None)
    return out


def discrete_effect(contract, check):
    """Use exact writes for credited changes. Preserve missed effects on abstentions."""
    if not contract:
        return dict(forecast="not_requested", status="not_requested", pixels=None, parts=[], phase=None)
    score = check["score"]
    parts = []
    for p, r in zip(contract["parts"], check["parts"], strict=True):
        parts.append(dict(kind=p["kind"], mode=p["mode"], status=r["status"],
                          predicted=len(p["writes"]), correct=r["correct"]))
    effect = None
    if check["changed"] is not None:
        effect = dict(actual=check["changed"])
        if score is not None:
            effect.update(score, assessed=check["changed"])
        else:
            effect.update(unassessed=check["changed"])
    return dict(forecast=contract["status"], status=check["status"], pixels=effect, parts=parts,
                phase=check.get("phase"), sources=contract["sources"],
                additional=contract.get("scope", []), contact=contract.get("contact"))


def measures(rows):
    rows = list(rows)
    pixels, counters, interventions_by_kind = Counter(), defaultdict(Counter), defaultdict(Counter)
    totals = Counter()
    for r in rows:
        a = r["operator"]
        pixels.update(a["pixels"] or {})
        for p in a["parts"]:
            counters[p["kind"]][p["status"]] += 1
        if a.get("phase"):
            counters["phase"][a["phase"]] += 1
        for key, trial in a["experiments"].items():
            d = interventions_by_kind[key]
            d["performed"] += 1
            d["changed"] += int(trial["changed"])
            d[a["status"]] += 1
            d["progress"] += int(r["levels"] > r["previous_level"])
        if a["status"] == "supported":
            if not a["pixels"]["actual"]:
                totals["no_final_change"] += 1
            elif all(p["kind"] in ("strip", "clock") or not p["predicted"] for p in a["parts"]):
                totals["strip_only"] += 1
            else:
                totals["other_changes"] += 1
    return dict(actions=len(rows), status=Counter(r["operator"]["status"] for r in rows),
                forecast=Counter(r["operator"]["forecast"] for r in rows),
                visual=Counter(r["visual"] for r in rows), supported_effects=totals,
                parts=dict(counters), pixels=pixels, experiments=dict(interventions_by_kind),
                calibration=calibration(r["operator"]["judgment"] for r in rows if r["operator"].get("judgment")),
                projection=projection_scores(r["operator"]["judgment"] for r in rows if r["operator"].get("judgment")),
                regulation=method_scores(r["operator"]["judgment"] for r in rows if r["operator"].get("judgment")),
                progress=[r["event"] for r in rows if r["levels"] > r["previous_level"]])


def observed_scopes(rows):
    """Deduplicate exact visible inputs for the same paid prediction question.

    Keep repeated counterexamples together and leave genuinely missing
    forecasts unknown. These are observation groups, without an assumption of
    independence. They answer the question of exact final-frame coverage.
    """
    groups = defaultdict(list)
    for row in rows:
        a = row["operator"]
        status = a["status"]
        if status == "boundary" or row["visual"] == "isolated":
            continue
        groups[a["view"]].append(status if status in ("supported", "refuted") else "unknown")
    return support_bounds(groups)


def operator_summary(rows):
    census = defaultdict(Counter)
    issued = defaultdict(list)
    for row in rows:
        effect = row["operator"]
        for item in effect["opportunities"]:
            c = census[item["id"]]
            c.update(menus=1, legal=item["legal"], offered=item["offered"], ready=item["ready"],
                     issued=item["selected"], unissued=item["legal"]-item["selected"])
        issued[effect["command"]].append(row)
    # A single capture cannot certify independent or exchangeable populations.
    return dict(**measures(rows), domains=dict(census), by_command={
                    k: dict(**measures(v), observed_views=observed_scopes(v)) for k, v in issued.items()
                },
                independent_sources=None, causal_effect=None, high_confidence=None)


class EffectReport:
    def __init__(self, public, session):
        self.public = public
        self.session = session
        self.replay = OperatorAudit()
        self.seen = set()
        self.slots = prior_routes(public, session)

    def receipt(self, key):
        require(key in self.seen, "Unseen slot source")
        raw = load(self.public / "events" / (key+".json"))
        require(raw["event_id"] == key, "Displaced slot source")
        return raw, json.loads(public_blob(self.public, raw["response_blob"]))

    def add(self, decision, check, event, prior, response):
        action = event["action"]
        require(decision["action"] == check["action"] == action, "Changed paid command")
        history = self.replay.history
        verify_slot_probes(self.session, decision, self.slots, prior, history)
        verify_plans(self.session, decision, self.slots, prior, history)
        verify_pulse_probes(self.session, decision, prior, history, self.replay.guides)
        self.replay.verify(self.session, decision, check, event, prior, response)
        relation = check.get("public_relation_feedback") or {}
        if relation.get("public_outcome"):
            observe_outcome(self.slots, relation["public_outcome"], event, self.receipt)
        a = discrete_effect(decision.get("response_operator"), check.get("response_operator"))
        arb = decision.get("task_arbitration") or {}
        view = (prior["game_id"], prior["guid"], prior["levels_completed"], prior["state"],
                sorted(prior["available_actions"]), prior["frame"][-1])
        a.update(command=command_label(action), view=sha256(encoded(view)).hexdigest(),
                 judgment=check.get("operator_judgment"),
                 experiments=interventions(arb, action), opportunities=[])
        if self.session.get("control_components_version") and arb:
            a["opportunities"] = checked_action_opportunities(decision, event, prior)["actions"]
        if action["id"] == 6:
            domain = decision["click_binding_domain"]
            grid = domain.get("grid_to_screen") or {}
            a.update(binding=domain["selected"], grid_to_screen=grid.get("address"))
        return a

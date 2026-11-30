"""Grade autonomous discovery and pre-action reuse of an executable definition."""

import json
from pathlib import Path

from tests.bench.check_unified_relations import capture
from tests.bench.check_v14_process import color_box, endpoint_counterfactual
from tests.bench.check_real_public import frozen_public_experiment
from tests.bench.measurement_audit import receipts


FIXTURE = """
import numpy as np
from arcengine import ARCBaseGame, Camera, Level, Sprite

class Fixture(ARCBaseGame):
    def __init__(self, seed=0):
        rng = np.random.default_rng(seed+7927)
        self.x = rng.integers(6,16,size=2)
        self.y = (int(rng.integers(5,15)),int(rng.integers(33,45)))
        self.pigment = rng.choice(np.arange(2,12),2,replace=False)
        self.width = [3,4]
        self.trials = 0
        self.first_new_effect = True
        board = np.zeros((64,64),dtype=np.int8)
        self.draw(board)
        super().__init__(GAME,[Level(sprites=[Sprite(board,name="board")])],
                         camera=Camera(width=64,height=64),available_actions=[1],seed=seed)

    def draw(self,board):
        board[:,:] = 0
        for x,y,width,color in zip(self.x,self.y,self.width,self.pigment):
            board[y:y+3,x:x+width] = color

    def step(self):
        action = self.action.id.value
        if action in (1,2):
            self.trials += 1
            i = action-1
            self.width[i] = min(self.width[i]+(1 if i==0 else 3),32)
            self.draw(self.current_level.get_sprites_by_name("board")[0].pixels)
            if action == 2 and self.first_new_effect:
                self.first_new_effect = False
                self._available_actions = [1]
            elif self.trials>=4:
                self._available_actions = [1,2]
        self.complete_action()
"""


def capture_open_definition(root, runtime, environment, directory):
    return capture(root, runtime, environment, directory, "open-definition", 949, fixture=FIXTURE, budget=15)


def read(path):
    return json.loads(path.read_bytes())


def raw_rows(public):
    from scripts.check_v13_process import check_command_binding
    events = receipts(public)
    result = []
    for event, observation in events.values():
        check_command_binding(public, event, observation["game_id"])
        if event["action"]["id"] == 0:
            continue
        name = event["command_ref"] + ".json"
        feedback, decision = read(public/"checks"/name), read(public/"decisions"/name)
        before = events[event["before_ref"]][1]
        assert event["event_id"] == feedback["event_ref"] and event["before_ref"] == decision["before_ref"]
        arbitration = frozen_public_experiment(decision,event,before,feedback,exploration_only=False)
        assert arbitration and arbitration["action"] == event["action"]
        predictions = read(public/"predictions"/name) if (public/"predictions"/name).is_file() else {}
        result.append(dict(event=event,before=before,after=observation,decision=decision,check=feedback,predictions=predictions,
                           task=decision.get("public_relation_task") or {},relation=feedback["public_relation_feedback"],arbitration=arbitration))
    return events, result


def observed_box(rule, row):
    if not all(k in rule for k in ("color","fixed","edge")):
        return None
    try:
        before = color_box(row["before"]["frame"][-1], rule["color"])
        actual = color_box(row["after"]["frame"][-1], rule["color"])
    except AssertionError:
        # Only the exact single filled-region evidence supports this independent oracle.
        return None
    if before is None or actual is None:
        return None
    expected = endpoint_counterfactual(rule,before)
    if expected is None or list(expected) != actual or actual == before:
        return None
    return {"before":before, "predicted":list(expected), "observed":actual}


def without_declared_experiment(arbitration):
    chosen=arbitration["choice"]["question"]
    rest=[offer for offer in arbitration["candidates"] if offer["question"] != chosen]
    ready=set(arbitration["ready"])
    if not any(p["question"] in ready for p in rest):
        ready={p["question"] for p in rest}
    groups={}
    for p in rest:
        if p["question"] in ready:
            a=p["action"]
            groups.setdefault((a["id"],a.get("x",-1),a.get("y",-1)),[]).append(p)
    if not groups:
        return None
    def rank(key):
        group=groups[key]
        merit=max((p["separation"],p["control"],p["contrast"] or p.get("unvisited",False),p.get("information",0)) for p in group)
        return merit,len({p["question"] for p in group})
    return groups[max(sorted(groups),key=rank)][0]["action"]


def verified_uses(row, definitions, events):
    """Re-evaluate the recorded expression on pixels before consulting actual feedback."""
    selected = row["arbitration"]["source"] in ("endpoint","relation")
    alternative = without_declared_experiment(row["decision"]["task_arbitration"]) if selected else None
    for claim in row["task"].get("transitions", ()):
        ref = claim["key"], claim["version"]
        signature = "endpoint-" + claim["key"]
        predicted = row["predictions"].get("predicted_values", {}).get(signature, {})
        if ref not in definitions or "box" not in predicted or "frame_index" in predicted:
            continue
        assert row["event"]["prediction_ref"] == row["event"]["command_ref"]
        assert row["predictions"]["created_before_command"] == {"command_id":row["event"]["command_ref"],"sequence":row["event"]["sequence"]}
        assert row["predictions"]["action"] == row["event"]["action"]
        source, expression = definitions[ref]
        value = observed_box(expression["rule"],row)
        if value is None or predicted.get("source") != value["before"] or predicted["box"] != value["predicted"]:
            continue
        tests = (row["relation"].get("feedback") or {}).get("transition_checks", ())
        realized = [t for t in tests if (t["key"],t["version"]) == ref and t["status"] == "established"]
        reads = set(claim["reads"])
        assert reads and all(events[r][0]["sequence"] < row["event"]["sequence"] for r in reads)
        if realized:
            yield dict(key=ref[0],version=ref[1],source=source["event"]["event_id"],
                       use=row["event"]["event_id"],reads=sorted(reads),rule=expression["rule"],measurement=value,
                       selected_experiment=selected,without_new_experiment=alternative)


def audit_discovery(public, *, require_selected=True):
    return discover_from_rows(*raw_rows(public),require_selected=require_selected)


def discover_from_rows(events, rows, *, require_selected=True):
    acquired, earlier_uses, tried, openings, seen_keys = {}, [], set(), {}, set()
    for row in rows:
        event = row["event"]
        action, identifier = event["action"]["id"], event["event_id"]
        for use in verified_uses(row, acquired, events):
            ref = use["key"], use["version"]
            guided = use["selected_experiment"] and use["without_new_experiment"] not in (None,event["action"])
            if ref in openings and (guided or not require_selected):
                opened, original_fit = openings[ref]
                hold = event["before_ref"]
                fit = set(acquired[ref][1]["reads"])
                if hold in fit or event["event_id"] in (set(use["reads"]) | fit):
                    continue
                # Reading the held-out state to apply a frozen rule is valid.
                # A source or earlier witness with the same frame is insufficient.
                training = fit | (set(use["reads"]) - {hold})
                if any(events[r][1]["frame"][-1] == row["before"]["frame"][-1] for r in training):
                    continue
                if row["before"]["frame"][-1] == opened["before"]["frame"][-1]:
                    continue
                old_input = observed_box(use["rule"],opened)["before"]
                if old_input == use["measurement"]["before"]:
                    continue
                return {"old_model_fitted":original_fit,
                        "open_experiment":{"event":opened["event"]["event_id"],"available":opened["before"]["available_actions"],
                                           "selected":opened["arbitration"],"other_fitted_action":events[original_fit["use"]][0]["action"]},
                        "new_definition":{"key":ref[0],"version":ref[1],"rule":use["rule"],"source":use["source"],
                                          "derivation_reads":acquired[ref][1]["reads"],"source_evaluation":observed_box(use["rule"],opened)},
                        "withheld_use":{**use,"public_prefix":hold,"earlier_fitting_and_witness_reads":sorted(training),
                                        "selected":row["arbitration"]}}
            earlier_uses.append(use)
        new = [c for c in row["relation"]["transition_observations"] if (c["key"],c["version"]) not in acquired]
        old = next((u for u in reversed(earlier_uses) if events[u["use"]][0]["action"]["id"] != action and
                    events[u["use"]][0]["action"]["id"] in row["before"]["available_actions"]),None)
        choice = (row["decision"]["task_arbitration"])["choice"]
        # The established model keeps predicting its own public effect; the new
        # action really competes with it and has never been executed.
        open_action = (old is not None and action not in tried and len(row["before"]["available_actions"]) > 1 and
                       not choice["control"] and choice["source"] in ("base","frontier","experiment") and
                       any(p["action"] == events[old["use"]][0]["action"] for p in row["decision"]["task_arbitration"]["candidates"]))
        for candidate in new:
            if observed_box(candidate["rule"],row) is None:
                continue
            ref=candidate["key"],candidate["version"]
            assert candidate["reads"] and identifier in candidate["reads"]
            assert all(events[r][0]["sequence"] <= event["sequence"] for r in candidate["reads"])
            acquired[ref] = row,candidate
            if open_action and candidate["key"] not in seen_keys and candidate["rule"]["color"] != old["rule"]["color"]:
                openings[ref] = row,old
        seen_keys.update(c["key"] for c in row["relation"]["transition_observations"])
        tried.add(action)
    raise AssertionError("Missing model fit -> freely selected novel action -> new executable definition -> prior-independent public reuse")


def main(config,run):
    from tddesc_tools.run import append_assertion,read_task,runtime_paths,write_json
    root=Path(__file__).resolve().parents[2]
    task=read_task(config)
    public=capture_open_definition(root,runtime_paths(root),task["environment_config"],run/"case")
    events,rows=raw_rows(public)
    report=discover_from_rows(events,rows)
    held=report["withheld_use"]["use"]
    cut=next(i for i,row in enumerate(rows) if row["event"]["event_id"] == held)
    source=report["open_experiment"]["event"]
    from copy import deepcopy
    removed=deepcopy(rows[:cut+1])
    for row in removed:
        if row["event"]["event_id"]==source:
            row["relation"]["transition_observations"]=[]
    negatives={}
    for label, prefix in (("before_heldout_receipt", rows[:cut]),("without_new_definition",removed)):
        try:
            discover_from_rows(events,prefix)
        except AssertionError:
            negatives[label]="rejected"
        else:
            raise AssertionError("A missing scientific step passed the public discovery oracle")
    report["negative_controls"]=negatives
    write_json(run/"public/open-discovery.json",report)
    append_assertion(run,"open_definition_reuse",True,["public/open-discovery.json","case/public/public-run.json"])
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(main(*(Path(arg).resolve() for arg in sys.argv[1:])))

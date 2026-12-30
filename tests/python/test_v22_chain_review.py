"""Post-hoc chronology, fixed contracts and non-overlapping evidence denominators."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts import v22_chain_review as review


class ExperimentOrder(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.build = review.capabilities.git("rev-parse", "HEAD").decode().strip()
        self.parts = []
        self.official = json.loads(review.capabilities.git("show", self.build+":config/official-public25-sources.json"))
        self.settings = review.settings(self.build)
        for index, name in enumerate(review.ORDER):
            root = self.base/name
            root.mkdir()
            self.parts.append(root)
            record = dict(self.settings, stage=name, verifier=dict(dirty=False, commit=self.build), uid=1, tools={},
                          build_root="fixed", runtime="native", source_sha256="sha", source_tree="tree",
                          backend=dict(versions=list(review.VERSIONS)), machine="worker")
            if name in ("readers", "derived", "refine"):
                record["official"] = self.official
            if name in (*review.PUBLIC, "transfer"):
                fixed = {k: record[k] for k in ("games", "verifier", "agent", "profile", "suite", "build_root")}
                record["launch"] = dict(**fixed, commit=self.build, launch_build=dict(source_sha256="sha"),
                                        unified_search_mode="full", unified_search_version=2, unified_search_build="sha",
                                        search_experiment_mode="full", search_experiment_version=1,
                                        native_action_category=record["backend"], official=self.official,
                                        budget=record["config"]["stages"][name],
                                        budget_source=review.SETTINGS["profile"]+"#stages."+name)
            status = dict(started_ns=1+2*index, ended_ns=2+2*index, stage=name, complete=True, schema=22)
            self.save(root, record, status)

    @staticmethod
    def save(root, record, status):
        body = json.dumps(record).encode()
        (root/"manifest.json").write_bytes(body)
        (root/"status.json").write_text(json.dumps(dict(status, manifest=sha256(body).hexdigest())))

    def test_resealed_research_group_must_not_be_accepted(self):
        folder = self.base/"public50"
        record = json.loads((folder/"manifest.json").read_text())
        status = json.loads((folder/"status.json").read_text())
        for case in [dict(record, research={}), dict(record, launch=dict(record["launch"],
                     unified_search_mode="no_failure", search_experiment_mode="no_failure"))]:
            self.save(folder, case, status)
            with self.assertRaisesRegex(ValueError, "research"):
                review.sequence(self.build, self.parts[:8])

    def test_missing_middle_duplicate_and_displaced_time(self):
        self.assertEqual([e["stage"] for e in review.sequence(self.build, self.parts[::-1])], list(review.ORDER))
        self.assertEqual(len(review.sequence(self.build, self.parts[:7])), 7)
        cost = review.stage_cost(review.sequence(self.build, self.parts))
        self.assertEqual((cost["stage_wall_ns"], cost["gap_ns"], cost["total_span_ns"]), (11, 10, 21))
        self.assertIsNone(cost["total_net_gain_ns"])
        for wrong in ([], self.parts[1:], self.parts[:4]+self.parts[5:], [self.parts[0]]*2):
            self.assertRaises(ValueError, review.sequence, self.build, wrong)
        root = self.parts[4]
        _, status = review.read(root, "status.json")
        _, entry = review.read(root, "manifest.json")
        for change in (dict(started_ns=8), dict(complete=False), dict(started_ns=True), dict(stage="refine")):
            self.save(root, entry, dict(status, **change))
            self.assertRaises(ValueError, review.sequence, self.build, self.parts)

    def test_resealed_wrong_game_build_backend_and_horizon(self):
        root = self.parts[7]
        _, status = review.read(root, "status.json")
        _, entry = review.read(root, "manifest.json")
        for field in ("games", "build_root", "tools", "runtime", "source_sha256", "agent", "machine", "config"):
            self.save(root, dict(entry, **{field: "other"}), status)
            self.assertRaises(ValueError, review.sequence, self.build, self.parts)
        for change in (dict(commit="x"), dict(native_action_category={}), dict(budget=300),
                       dict(budget_source="other"), dict(official=dict(self.official, catalog_sha256="wrong")),
                       dict(official=dict(self.official, engine="changed"))):
            self.save(root, dict(entry, launch=dict(entry["launch"], **change)), status)
            self.assertRaises(ValueError, review.sequence, self.build, self.parts)
        (root/"status.json").write_text('{"stage":"public50","stage":"intervention"}')
        self.assertRaises(ValueError, review.read, root, "status.json")

    def test_forged_parents_in_both_directions(self):
        seals = review.sequence(self.build, self.parts)
        stages = [dict(r, build=self.build) for r in seals]
        for i in (3, 4, 5):
            stages[i]["derivation"] = {"seal": "same"}
        for i in (8, 10):
            stages[i]["parent"] = {n: stages[i-1][n] for n in ("manifest", "status")}
        batch = dict(build=self.build, stages=stages)
        review.confirm_links(seals, batch)
        for index, field in ((4, "derivation"), (5, "derivation"), (8, "parent"), (10, "parent"), (10, "build")):
            changed = deepcopy(batch)
            changed["stages"][index][field] = "forged"
            self.assertRaises(ValueError, review.confirm_links, seals, changed)


class Obligations(TestCase):
    def test_signed_service_regressions_never_offset_unmeasured_training(self):
        trial = dict(cost=dict(medians=dict(parent={"elapsed_ns": 12}, candidate={"elapsed_ns": 15}),
                               samples=dict(parent=[dict(elapsed_ns=12)]*8,
                                            candidate=[dict(elapsed_ns=15)]*7 + [dict(elapsed_ns=6)])),
                     oracle_ns=9, totals=dict(paid=250))
        cost = review.service_cost(trial)
        self.assertEqual((cost["service_reduction_ns"], cost["total_sample_reduction_ns"], cost["slower_samples"]),
                         (-3, -15, 7))
        self.assertEqual(cost["oracle_ns"], 9)
        trial["cost"]["samples"]["candidate"].pop()
        self.assertRaises(ValueError, review.service_cost, trial)

    def test_one_observation_many_links_and_earlier_build_without_credit(self):
        cap = review.capabilities
        records = cap.read_index(cap.git("show", cap.PLAN+":"+cap.INDEX))
        work = cap.bind_workplan(records, (cap.ROOT/"config/v22_workplan.json").read_bytes())
        facets = list(cap.FACETS)
        for row in records:
            row.update(evidence=[0, 1], observed=dict(dict.fromkeys(facets, 0), specialist=1),
                       previous=[1], unknown=[f for f in facets if f != "specialist"])
        entries = [dict(source=0, facets=["specialist"]), dict(source=0, facets=["dispatch"], public={"build": "old"})]
        data = dict(build="b", workplan=work, items=records, evidence=entries, stages=[dict(build="b")],
                    summary=dict(observed=dict(dict.fromkeys(facets, 0), specialist=78)))
        measured = review.task_facets(data)
        self.assertEqual((len(measured["categories"]), len(measured["tasks"])), (20, 78))
        self.assertIn("dispatch", measured["tasks"]["78"]["unknown"])
        for edit in (dict(evidence=[0, 0]), dict(evidence=[0, 2]), dict(unknown=[]), dict(previous=[]),
                     dict(observed=dict(records[0]["observed"], dispatch=1)), dict(id="03")):
            self.assertRaises(ValueError, review.task_facets, dict(data, items=[dict(records[0], **edit), *records[1:]]))
        self.assertRaises(ValueError, review.task_facets, dict(data, items=records[:-1]))
        self.assertRaises(ValueError, review.task_facets, dict(data, summary=dict(observed={"specialist": 78})))
        work["categories"][0]["tasks"].append(78)
        self.assertRaises(ValueError, review.task_facets, data)

    def test_nine_schedules_per_first_issue_without_dispatch_credit(self):
        game = dict(schedule_programs=2, schedules=18, apo_hits=2, schedule_ns=150, schedule_bytes=30)
        for mode in review.SCHEMES:
            game[mode+"_visits"] = 3
        costs = {str(i): game.copy() for i in range(25)}
        checked = dict(schedules=450, control=False, totals=dict(payments=1250))
        result = review.schedules(costs, checked)
        self.assertEqual(result["modes"]["apo"]["hits"], 50)
        self.assertIsNone(result["online_dispatch"])
        self.assertIsNone(result["net_savings_ns"])
        for edit in (dict(apo_hits=0), dict(schedules=17), dict(histo_visits=0), dict(ana_visits=True),
                     dict(chrono_ns=-1)):
            wrong = costs.copy()
            wrong["1"] = dict(game, **edit)
            self.assertRaises(ValueError, review.schedules, wrong, checked)
        self.assertRaises(ValueError, review.schedules, costs, dict(checked, control=True))

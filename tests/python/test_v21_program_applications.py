from copy import deepcopy
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.v14_public_prefix import read_public_check, read_public_decision_and_prediction
from scripts.v21_effect_rewrites import (
    check_release, check_worker_output, movement_projection, read_effect_release, recovered_sites,
)
from scripts.v21_program_applications import ProgramApplications, live_jobs
from scripts.v21_scoped_claims import digest


class ReboundMechanism(unittest.TestCase):
    def test_selected_claims_do_not_restore_an_omitted_spatial_forecast(self):
        from scripts.v14_public_prefix import expand_effect_claims

        command = {"id": 2}
        reads = ["source", "current"]
        task = dict(intent="test_rebound_omission", reads=reads, action=command,
                    obligation=dict(before="current", reads=reads.copy()))
        event = dict(event_id="response", before_ref="current", action=command)
        query = dict(holds=True, value=[1, 0], channel="translation-2-3", guard="proven",
                     semantics="sufficient", context="context", definition_version="model", semantic_digest="body",
                     qualification="scope", port=1, before_ref="current", window="final", phase=-1,
                     numeric_scope=None, expression=None, definition_reads=["lib"], action=command,
                     query_ref="one")
        decision = dict(action=command, before_ref="current", mechanism_version="model", definition_refs=["lib"],
                        effect_declarations=[query], public_relation_task=task)
        prediction = dict(model_version=None, guard_truth="unknown", enumeration_complete=False,
                          binding=[], assumptions=[task["intent"]], action=command, query_scope=["claim-one"],
                          event_reads=reads.copy(), predicted_values={}, effect_claim_view={})
        expand_effect_claims(prediction, [query])
        check = dict(event_ref="response", expected={"translation-2-3": [1, 0]}, definition_refs=["lib"])
        case = ProgramApplications(None)
        case.observe(event, decision, prediction, check, {}, {})
        report = case.report()
        self.assertEqual([item["event"] for item in report["withheld"]], ["response"])
        self.assertEqual((report["matched"], report["predictions"]), (0, []))
        for edit in (
            lambda d, p, c: d.pop("public_relation_task"),
            lambda d, p, c: d.update(mechanism_version="other"),
            lambda d, p, c: d["public_relation_task"]["obligation"].update(before="elsewhere"),
            lambda d, p, c: p.update(guard_truth=True),
            lambda d, p, c: p.update(enumeration_complete=True),
            lambda d, p, c: p.update(model_version="model"),
            lambda d, p, c: p.update(model_version="other"),
            lambda d, p, c: p.update(event_reads=["current"]),
            lambda d, p, c: p["predicted_values"]["claim-one"].update(value=[0, 1]),
            lambda d, p, c: p["predicted_values"].update(c["expected"]),
            lambda d, p, c: c.update(definition_refs=[]),
        ):
            d, p, c = deepcopy((decision, prediction, check))
            edit(d, p, c)
            p["query_scope"] = sorted(p["predicted_values"])
            with self.assertRaises(ValueError):
                case.observe(event, d, p, c, {}, {})

    def test_completed_choice_reopens_only_its_original_fit(self):
        from scripts import v14_public_validation as review

        event = dict(event_id="later", before_ref="before", sequence=3, response_blob="pixels", command_ref="issued")
        work = dict(before="before", response="pixels", sequence=3, stage="event_fit",
                    dispatch="ticket", decision="digest")
        fit = dict(event="later", sequence=3, build="old", changes=dict(phase="event_fit"),
                   response="pixels", cognitive_progress=dict(open={"later": work}))
        dispatch = dict(event="before", changes=dict(phase="dispatch"), sequence=2, build="old")
        closed = dict(event="later", sequence=3, build="old", changes=dict(phase="settled"),
                      cognitive_progress=dict(open={}), parent="middle")
        middle = dict(event="later", sequence=3, changes=dict(phase="review"), parent="fit")
        data = dict(fit=fit, ticket=dispatch, done=closed, middle=middle)

        def read(rows, start):
            with (patch.object(review, "public_blob", side_effect=lambda _, k: json.dumps(rows[k])),
                  patch.object(review, "read_public_file", return_value=("digest", None))):
                return review.effect_choice_dispatch(None, event, dict(manifest=start))

        self.assertEqual(read(data, "fit"), dispatch)
        self.assertEqual(read(data, "done"), dispatch)
        for edit in (
            lambda db: db["fit"]["cognitive_progress"]["open"].clear(),
            lambda db: db["fit"].update(event="unrelated", parent="ticket"),
            lambda db: db["ticket"].update(build="other"),
            lambda db: db["ticket"].update(sequence=4),
            lambda db: db["ticket"].update(event="later"),
            lambda db: db["fit"]["cognitive_progress"]["open"]["later"].update(decision="unbound"),
            lambda db: db["fit"]["cognitive_progress"]["open"]["later"].update(response="unbound"),
        ):
            altered = deepcopy(data)
            edit(altered)
            with self.assertRaises(ValueError):
                read(altered, "done")


class EffectSites(unittest.TestCase):
    def test_nullary_library_call_expands_inside_each_bound_relation(self):
        from tests.bench.v14_numeric_process import term_text, unpack_term
        vector = dict(kind="Call", operator="vec",
                      args=[dict(kind="Const", sort="Integer", value=x) for x in (4, 0)])
        literal = dict(kind="Call", operator="common", args=[])
        wrapper = dict(kind="Call", operator="link", args=[dict(kind="Param", index=0),
                       dict(kind="Param", index=1), literal])
        definitions = dict(common=dict(body=vector, arity=0), move=dict(body=wrapper, arity=2))
        self.assertEqual(term_text(literal), "common")
        expected = "(pair (link $0 $1 (vec i4 i0)) (link $2 $3 (vec i4 i0)))"
        for text in ("(pair (move $0 $1) (move $2 $3))",
                     "(pair (link $0 $1 common) (link $2 $3 (common)))"):
            self.assertEqual(unpack_term(text, definitions), expected)
        self.assertEqual(unpack_term("common", definitions), "(vec i4 i0)")
        self.assertEqual(unpack_term("other", definitions), "other")
        self.assertNotEqual(unpack_term("(pair (move $0 $1) (move $3 $2))", definitions), expected)
        vector["args"][0]["value"] = 7
        self.assertNotEqual(unpack_term("(pair (move $0 $1) (move $2 $3))", definitions), expected)

    def test_invalid_nullary_expansions_fail_closed(self):
        from tests.bench.v14_numeric_process import unpack_term
        definitions = dict(a=dict(arity=0, body=dict(kind="Call", operator="b", args=[])),
                           b=dict(arity=0, body=dict(kind="Call", operator="a", args=[])),
                           c=dict(arity=1, body=dict(kind="Param", index=0)))
        for text in ("a", "(a)", "(a x)", "c", "(c)", "(c 2 3)", "(x 2", "x y", "?#1", "()", ""):
            with self.subTest(text=text), self.assertRaises(ValueError):
                unpack_term(text, definitions)

    def test_repeated_parameter_and_nested_reader(self):
        slot = dict(kind="Slot", index=0)
        param = dict(kind="Param", index=0)
        duplicate = dict(kind="Call", operator="pair", args=[param, param])
        original = dict(kind="Call", operator="pair", args=[slot, slot])
        compiled = dict(kind="Call", operator="lib_fold", args=[slot])
        step = dict(kind="rule", rule_id="def.lib_fold", site_path=[], direction="reverse",
                    substitution=[dict(parameter=0, term=slot)], premise_refs=[])
        proof = dict(left_term=original, right_term=compiled, steps=[step])
        definitions = {"lib_fold": dict(body=duplicate)}
        self.assertEqual(recovered_sites(proof, definitions), {(): {(), (0,), (1,)}})
        for changed in (dict(site_path=[-1]), dict(direction="forward"), dict(premise_refs=["unproved"]),
                        dict(substitution=[]), dict(rule_id="def.other")):
            with self.assertRaises(ValueError):
                recovered_sites(dict(proof, steps=[dict(step, **changed)]), definitions)
        # A packed source call owns both outputs. A child occurrence alone
        # must not be cited as a proof of a complete projected port.
        self.assertEqual(movement_projection(compiled, definitions, [1], [("leaf", {(0,)})]), [])
        self.assertEqual(movement_projection(compiled, definitions, [1, 2], [("both", {()})]), ["both"])
        self.assertEqual(movement_projection(original, {}, [1], [("first", {(0,)}), ("other", {(1,)})]), ["first"])
        self.assertEqual(movement_projection(original, {}, [1, 2], [("first", {(0,)})]), [])

    def test_native_temporary_name_is_not_a_definition_id(self):
        base = dict(job_id="job-1", codec_version="v", protocol_version="p", input_scope_complete=True)
        body = dict(kind="Param", index=0)
        definition = dict(body=body, parameter_sorts=["Role"], result_sort="Role", semantic_digest="meaning",
                          temporary_name="fn_0")
        ref = "lib_" + digest([["Role"], "Role", "?#0", "meaning"])
        result = dict(base, round_index=1, input_sha256="input", round_committed=True, definitions=[definition],
                      rewritten_programs=["(fn_0 $0)"], calls=[dict(definition_ref="fn_0")],
                      proofs=[dict(rule_id="def.fn_0")], cost={"post_rewrite_baseline": "2"})
        bundle = dict(input_sha256="input", round_index=1, library=[dict(stable_id=ref, definition=definition)],
                      new_definition_ids=[ref], rewritten_programs=[f"({ref} $0)"], calls=[dict(definition_ref=ref)],
                      proofs=[dict(rule_id="def."+ref)], cost={"engine_reported_post_rewrite_baseline": "2"})
        check_worker_output(base, result, bundle)
        for patch_ in (dict(input_sha256="other"), dict(round_committed=False), dict(calls=[]),
                       dict(proofs=[]), dict(rewritten_programs=["(fn_00 $0)"]), dict(input_scope_complete=False)):
            with self.assertRaises(ValueError):
                check_worker_output(base, dict(result, **patch_), bundle)


@unittest.skipUnless(os.environ.get("TDDE_EFFECT_RELEASE"), "Native LS20 effect publication")
class OriginalEffectPrograms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.public = Path(os.environ["TDDE_EFFECT_RELEASE"])
        path = sorted((cls.public / "learning").glob("job-*/observations.json"))[0]
        cls.job = json.loads(path.read_bytes())
        assessment = json.loads((path.parent / "assessment.json").read_bytes())
        cls.version = assessment["publication"]
        cls.bundle = read_effect_release(cls.public, path.parent.relative_to(cls.public), assessment)

    def test_exact_job_record_includes_worker_metrics_and_frozen_policy(self):
        from scripts.v21_effect_rewrites import raw

        folder = Path("learning/job-000001")
        assessment = json.loads(raw(self.public, folder / "assessment.json"))

        def substitute(public, path):
            data = raw(public, path)
            if path.name != substituted:
                return data
            if substituted == "result.json":
                result = json.loads(data)
                result["round_metrics"] = {}
                return json.dumps(result).encode()
            return data + b" "

        for substituted in ("config.toml", "rules.json", "result.json"):
            with self.subTest(substituted), patch("scripts.v21_effect_rewrites.raw", substitute):
                with self.assertRaises(ValueError):
                    read_effect_release(self.public, folder, assessment)

    def test_rederive_all_occurrences(self):
        def verify(bundle):
            return check_release(bundle, self.job["bindings"], self.version)

        record = verify(self.bundle)
        self.assertEqual((record["programs"], record["calls"], record["steps"]), (8, 14, 52))
        self.assertEqual(len(record["rules"]), 16)
        for edit in (
            lambda u: u["calls"].pop(),
            lambda u: u["calls"][0]["source_occurrences"].pop(),
            lambda u: u["calls"][1].update(proof_ref="unrelated"),
            lambda u: u["calls"][1].update(argument_terms=[]),
            lambda u: u["proofs"][0]["steps"][0].update(substitution=[]),
            lambda u: u["proofs"][0]["steps"].pop(),
            lambda u: u["proofs"][1].update(proof_id=u["proofs"][0]["proof_id"]),
            lambda u: u["origins"][0].update(source_kind="constructed"),
            lambda u: u["origins"][0].update(slot_bindings_ref="other"),
            lambda u: u["origins"][0].update(expression_path=[0]),
            lambda u: u["library"][0]["definition"].update(parameter_reads=[]),
            lambda u: u["library"][0]["definition"].update(body_cost="1"),
            lambda u: u["library"][0]["definition"].update(semantic_digest="changed"),
            lambda u: u["library"][0]["definition"].update(closed_lambda_text="(lam $0)"),
            lambda u: u["slot_context"][0].update(sort="RoleAfter"),
            lambda u: u["cost"].update(output_programs="1"),
        ):
            case = deepcopy(self.bundle)
            edit(case)
            with self.assertRaises(ValueError):
                verify(case)

    def test_retract_dispatch_release_and_restore(self):
        command = "c000000019.json"
        event = json.loads(next((self.public / "events").glob("*-" + command)).read_bytes())
        decision, prediction = read_public_decision_and_prediction(self.public, command)
        check = read_public_check(self.public, command)
        source = next(r["event_ref"] for r in self.bundle["origins"] if r["program_index"] == 1)
        case = ProgramApplications(self.public)
        case.register(self.public / "learning/job-000001", self.job)
        groups = {source: source, event["event_id"]: event["event_id"]}
        args = (event, decision, prediction, check, {}, groups)
        case.observe(*args)
        with patch("scripts.v21_program_applications.live_jobs", return_value=("other", {})):
            case.observe(*args)
        case.observe(*args)
        initial, removed, restored = case.report()["predictions"]
        self.assertEqual([initial["matches"], removed["matches"], restored["matches"]], [1, 0, 1])
        self.assertEqual(initial, restored)
        self.assertEqual(initial["application"]["source"], source)
        self.assertEqual([r["source_port"] for r in initial["application"]["ports"]], [2, 3])
        self.assertEqual(case.report()["checked"], 0)
        # A distinct active publication can offer the same rule. Do not select
        # a training lineage arbitrarily when the issued claims cannot distinguish it.
        _, rule, binding = next(r for r in case.rules[source] if r[1]["rule"] == initial["application"]["rule"])
        case.rules[source].append(("other_job", dict(rule, publication="other_release"), binding))
        head, jobs = live_jobs(self.public, event)
        with patch("scripts.v21_program_applications.live_jobs",
                   return_value=(head, dict(jobs, other_job="other_release"))):
            case.observe(*args)
        self.assertEqual(case.report()["ambiguous"], 1)
        self.assertIsNone(case.selected[-1]["application"])
        case.rules[source].pop()
        for key in ("actual", "assessments"):
            saved = check[key]
            check[key] = {name: None if key == "actual" else "refuted" for name in saved}
            with self.assertRaises(ValueError):
                case.observe(event, decision, prediction, check, {q["query_ref"]: q["status"]
                             for q in check["effect_query_checks"]}, groups)
            check[key] = saved
        q = next(q for q in decision["effect_declarations"] if q["definition_version"] == decision["mechanism_version"]
                 and q["predicate"] == digest([]))
        q["source_slice"]["query"] = "another-port"
        with self.assertRaises(ValueError):
            case.observe(*args)

    def test_public_meter_cells_not_a_second_vote(self):
        from scripts.check_v13_process import public_response
        from scripts.v21_question_readings import program_port_measurements

        def receipt(ref):
            e = json.loads((self.public / "events" / (ref + ".json")).read_bytes())
            return e, public_response(self.public, e)

        all_events = {r.stem for r in (self.public / "events").glob("*.json")}
        case = ProgramApplications(self.public)
        for job in sorted((self.public / "learning").glob("job-*/observations.json")):
            case.register(job.parent, json.loads(job.read_bytes()))
        for n, expected in ((22, 23), (24, 21)):
            name = f"c{n:09d}"
            event, response = receipt(next(ref for ref in all_events if ref.endswith(name)))
            prior = receipt(event["before_ref"])[1]
            earlier = {ref for ref in all_events if ref[-10:] < name}
            decision, forecast = read_public_decision_and_prediction(self.public, name + ".json")
            paid = read_public_check(self.public, name + ".json")

            def measure(queries):
                return program_port_measurements(queries.keys(), queries, paid, forecast, event,
                                                 prior, response, earlier, receipt)

            def observe():
                case.observe(event, decision, forecast, paid, {}, {r: r for r in all_events}, measure=measure)

            observe()
            selected = case.selected[-1]
            self.assertEqual(len(selected["measurements"]), 2)
            ports = selected["application"]["ports"]
            self.assertEqual(len(ports), 3)
            meter = next(p for p in ports if p["channel"].startswith("measurement-"))
            self.assertEqual(meter["actual"], expected)
            self.assertEqual(meter["result"], "supported")
            self.assertTrue(all(a["checked"] for a in meter["answers"]))
            paid["actual"][meter["channel"]] = expected + 1
            with self.assertRaises(ValueError):
                observe()
            paid["actual"][meter["channel"]] = expected
            declaration = next(t for t in decision["effect_declarations"] if t["query_ref"] in selected["measurements"])
            verdict = next(v for v in paid["effect_query_checks"] if v["query_ref"] == declaration["query_ref"])
            verdict["actual"] += 1
            with self.assertRaises(ValueError):
                observe()
            verdict["actual"] -= 1
            decision["effect_declarations"].append(declaration)
            paid["effect_query_checks"].append(verdict)
            with self.assertRaises(ValueError):
                observe()
        self.assertEqual(case.report()["results"], {"supported": 2})

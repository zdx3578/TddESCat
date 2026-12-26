"""Receipt and startup checks for the live finite-diagram backend."""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v21_action_category import verify_category, verify_ticket


class NativeTickets(unittest.TestCase):
    def setUp(self):
        self.proof = dict(version=1, versions=["4.16.1", "2026.12-24", "2026.12-05"],
                          covers=[dict(rows=[[0]*7 + [3], [0, 0, 1, 0, 0, 0, 0, 2], [0, 1, 0, 0, 0, 0, 0, 1]],
                                       uses=2, classes=3, diagrams=3, mask=6, unresolved=1)],
                          equalizers=[dict(basis=[[-1, 7], [4, 4]], weights=[2, 4], selected=[2], uses=2)])
        self.session = dict(common_action_version=45, native_action_category=dict(
            version=1, program="0"*64, binary="b"*64))

    def test_counterexamples_multiplicity_and_source(self):
        counts = verify_ticket(dict(version=45, category=self.proof), self.session)
        self.assertEqual(counts["cap_pairs"], 8)
        self.assertEqual(counts["cap_inseparable"], 2)
        self.assertEqual(counts["cap_agreed"], 4)
        self.assertEqual(counts["cap_compared"], 6)
        self.assertEqual(counts["cap_projected"], 2)
        self.assertEqual(counts["cap_covers"], 2)
        self.assertEqual(counts["cap_distinct_covers"], 1)
        self.assertEqual(verify_ticket(dict(version=45, category=None), dict(common_action_version=45)), {})
        self.assertEqual(verify_ticket(dict(version=44), dict(common_action_version=44)), {})

    def test_rejects_mutation_and_nonminimum_separator(self):
        for table, changes in (("covers", [dict(mask=2), dict(mask=7), dict(uses=False), dict(unresolved=0),
                                           dict(classes=2), dict(diagrams=0), dict(rows=[[1]*8])]),
                               ("equalizers", [dict(weights=[1, 4]), dict(weights=[False, 9]), dict(selected=[1]),
                                               dict(selected=[2, 2]), dict(basis=[[1, 1], [1, 1]])])):
            for change in changes:
                bad = deepcopy(self.proof)
                bad[table][0].update(change)
                with self.assertRaises(ValueError):
                    verify_category(bad)
            duplicate = deepcopy(self.proof)
            duplicate[table] *= 2
            with self.assertRaises(ValueError):
                verify_category(duplicate)

    def test_no_silent_fallback_or_relabeling(self):
        self.assertEqual(verify_ticket(None, self.session, isolated=True), {})
        for ticket in (None, dict(version=45), dict(version=45, category=None), dict(version=44, category=self.proof)):
            with self.assertRaises(ValueError):
                verify_ticket(ticket, self.session)
        for session in (dict(common_action_version=45), dict(common_action_version=44),
                        dict(self.session, native_action_category={"binary": "changed"})):
            with self.assertRaises(ValueError):
                verify_ticket(dict(version=45, category=self.proof), session)

    @unittest.skipUnless(os.environ.get("TDDE_CAP_CASE"), "requires native GAP fixture")
    def test_gap_proofs(self):
        counts = verify_category(json.loads(Path(os.environ["TDDE_CAP_CASE"]).read_bytes()))
        self.assertEqual((counts["cap_covers"], counts["cap_distinct_covers"]), (72, 36))
        self.assertEqual((counts["cap_equalizers"], counts["cap_compared"]), (2, 10))

    def test_batch_rejects_silent_downgrade_and_changed_backend(self):
        from scripts.v21_capture_identity import action_category_identity, check_action_category

        with TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            public = Path(tmp)
            settings = public / "action-category.toml"
            os.environ.update(TDDE_ACTION_CAP_GAP=sys.executable, TDDE_ACTION_CAP_ROOTS=tmp)
            with self.assertRaisesRegex(ValueError, "Missing required"):
                action_category_identity(settings)
            content = (f'schema_version = 1\nexecutable = "{sys.executable}"\npackage_roots = ["{tmp}"]\n'
                       '[versions]\ngap = "4.16.1"\ncap = "2026.12-24"\nfinsets_for_cap = "2026.12-05"\n')
            settings.write_text(content)
            identity = action_category_identity(settings)
            self.assertEqual(identity["version"], 2)
            self.assertEqual(identity["versions"], self.proof["versions"])
            os.environ.clear()
            self.assertEqual(identity, action_category_identity(settings))
            for bad in (content.replace(sys.executable, "relative"), content.replace(tmp, tmp+"/missing"),
                        content.replace("4.16.1", ""), content.replace("cap =", "oops ="),
                        content.replace(" = 1", " = true"), content.replace(f'["{tmp}"]', f'["{tmp}", "{tmp}/."]')):
                settings.write_text(bad)
                with self.assertRaises(ValueError):
                    action_category_identity(settings)
            settings.write_text(content.replace("4.16.1", "4.16.2"))
            self.assertNotEqual(identity["settings"], action_category_identity(settings)["settings"])
            seal = dict(native_action_category=identity)
            (public / "learning").mkdir()
            pin = public / "learning/session.json"
            pin.write_text(json.dumps(seal))
            check_action_category(public, seal)
            for changed in ({}, dict(native_action_category=None), self.session):
                pin.write_text(json.dumps(changed))
                with self.assertRaisesRegex(ValueError, "sealed launch"):
                    check_action_category(public, seal)

    def test_native_protocol_requires_an_exact_loaded_version(self):
        proof = dict(self.proof, version=2, bindings=[])
        backend = dict(version=2, program="a"*64, binary="b"*64, settings="c"*64, versions=proof["versions"])
        ticket = dict(version=54, category=proof)
        session = dict(common_action_version=54, native_action_category=backend)
        self.assertEqual(verify_ticket(ticket, session)["cap_pairs"], 8)
        for changed in (None, self.session["native_action_category"], dict(backend, settings=""),
                        dict(backend, versions=["4.16.2", *proof["versions"][1:]])):
            with self.assertRaises(ValueError):
                verify_ticket(ticket, dict(session, native_action_category=changed))

    def test_no_backend_in_role_environment(self):
        from tddesc_tools import isolation

        with patch.object(isolation, "julia_depot_path", return_value="depot"), patch.dict(os.environ, {}, clear=True):
            keys = ("TDDE_ACTION_CAP_GAP", "TDDE_ACTION_CAP_ROOTS")
            os.environ.update(dict(zip(keys, [sys.executable, str(Path.cwd())], strict=True)))
            for role in ("solver", "service"):
                self.assertFalse(set(keys) & isolation.role_environment({}, role).keys())

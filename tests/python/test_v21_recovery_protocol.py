from unittest import TestCase

from scripts.v21_generator_ledger import checkpoint_protocol


class RecoveryProtocol(TestCase):
    def test_owners_and_recovery_tag_must_match_the_original_protocol(self):
        common = dict(preservation_feedback_version=1, method_pair_version=1, generator_lineage_version=1,
                      cover_modifier_version=2, recursive_discovery_version=7, window_effect_reference_version=1)
        session = dict(common, frozen=False, self_diagnosis_version=3, response_operator_version=44)
        run = dict(common, intervention=None, ticket=None, track_source_prefix=True, enforce_ordinary_closure=True,
                   diagnosis_final=False, diagnosis_version=3)
        checkpoint_protocol(run, session, {})
        reader = dict(cover_reader_version=1, receipt_guard_version=1, reader_derivation_version=1)
        checkpoint_protocol(dict(run, **reader), dict(session, **reader), {})
        for changed in (False, 0, True, 2):
            with self.assertRaises(ValueError):
                checkpoint_protocol(dict(run, **reader), dict(session, **dict(reader, reader_derivation_version=changed)), {})
        with self.assertRaises(ValueError):
            checkpoint_protocol(dict(run, **reader), dict(session, cover_reader_version=1, receipt_guard_version=1), {})
        for field in run:
            bad = run.copy()
            bad.pop(field)
            with self.subTest(field=field), self.assertRaises(ValueError):
                checkpoint_protocol(bad, session, {})
        from tests.bench.v14_computation_process import digest
        current = dict(session, session_execution_version=1, numeric_relevance_version=1)
        bound = dict(run, session_digest=digest(current))
        checkpoint_protocol(bound, current, {})
        for record, cfg in ((run, current), (bound, session), (bound, dict(current, numeric_relevance_version=0)),
                            (bound, dict(current, session_execution_version=True))):
            with self.assertRaises(ValueError):
                checkpoint_protocol(record, cfg, {})

        repair = dict(run, recovery="maintenance")
        manifest = dict(recovery="maintenance", changes=dict(phase="settled"))
        checkpoint_protocol(repair, session, manifest)
        for damaged in (dict(manifest, recovery="reset"), dict(manifest, generator_revision={}),
                        dict(manifest, changes=dict(phase="dispatch"))):
            with self.assertRaises(ValueError):
                checkpoint_protocol(repair, session, damaged)
        for bad in (dict(repair, diagnosis_final=True), dict(repair, method_pair_version=True),
                    dict(repair, ticket="again"), dict(repair, enforce_ordinary_closure=False)):
            with self.assertRaises(ValueError):
                checkpoint_protocol(bad, session, manifest)

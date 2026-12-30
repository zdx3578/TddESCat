"""Check source-only public reviews separately from shared build identity."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]

from scripts import v22_health_review, v22_reflection
from scripts.v22_health_catalog import load_catalog
from tests.bench.v22_transfer_evidence import build_identity
from tests.python.test_v22_transfer import manifest


def pair(collector=b""):
    games = [f"f{i}-revision" for i in range(25)]
    source, target = (manifest(games, stage) for stage in ("public300", "transfer"))
    for item in (source, target):
        item["config"]["solver_protocol"] = 57
        item["verifier"]["commit"] = item["launch"]["commit"] = "a"*40
        item["verifier"]["scripts"] = {"v22_revision_study.py": "pin",
                                      "v22_acceptance.py": sha256(collector).hexdigest()}
        item["launch"]["window_storage"] = "json-gzip-v2"
    source["launch"].update(review_verification=v22_reflection.VERSION,
                            step_health_version=v22_health_review.VERSION, effect_review_version=1,
                            category_progress_version=1, read_health_version=1, step_health_contract=load_catalog()["digest"])
    return source, target


class TransferBuild(unittest.TestCase):
    @patch("scripts.v22_capabilities.git", return_value=b"")
    def test_source_observers_have_no_authority_on_the_target(self, git):
        source, target = pair()
        self.assertEqual(build_identity(source, "public300"), build_identity(target, "transfer"))
        for k in set(source["launch"]) - set(target["launch"]):
            for drop in (False, True):
                modified = deepcopy(source)
                if drop:
                    modified["launch"].pop(k)
                else:
                    modified["launch"][k] = True
                with self.subTest(field=k, omitted=drop), self.assertRaises(ValueError):
                    build_identity(modified, "public300")
            changed = deepcopy(target)
            changed["launch"][k] = source["launch"][k]
            with self.assertRaises(ValueError):
                build_identity(changed, "transfer")
        changed = deepcopy(target)
        changed["launch"]["extra"] = True
        self.assertNotEqual(build_identity(source, "public300"), build_identity(changed, "transfer"))
        changed = deepcopy(target)
        changed["verifier"]["scripts"]["v22_revision_study.py"] = "stale"
        self.assertNotEqual(build_identity(source, "public300"), build_identity(changed, "transfer"))

    def test_source_references_require_the_bound_collector_and_cannot_move(self):
        collector = b'launch["health_reference_version"] = 1'
        source, target = pair(collector)
        with patch("scripts.v22_capabilities.git", return_value=collector):
            with self.assertRaises(ValueError):
                build_identity(source, "public300")
            source["launch"]["health_reference_version"] = 1
            self.assertEqual(build_identity(source, "public300"), build_identity(target, "transfer"))
            target["launch"]["health_reference_version"] = 1
            with self.assertRaises(ValueError):
                build_identity(target, "transfer")
        with patch("scripts.v22_capabilities.git", return_value=b""), self.assertRaises(ValueError):
            build_identity(source, "public300")


class OriginReview(unittest.TestCase):
    def test_a_transport_retry_has_a_shorter_selected_horizon(self):
        from tempfile import TemporaryDirectory
        from scripts.v21_collect import save
        from scripts.v21_capture_identity import file_digest
        from scripts.v22_receipts import batch_horizon
        from scripts.v22_review_timing import report
        from tests.bench.v22_transfer_evidence import public_reviews, digest
        seal = pair()[0]["launch"]
        games = seal["games"]
        billing = {k: dict(selected=300-int(i == 0), earlier=int(i == 0), win=False) for i, k in enumerate(games)}
        horizon = batch_horizon(games, 300, billing)
        batch = dict(games={g: dict(actions=t["selected"], diagnostic=dict(earlier_charges=t["earlier"]), win=False)
                            for g, t in billing.items()})
        rows, attempts = [], []
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            checks = folder/"checks"
            for game, charges in billing.items():
                dossier = checks/game
                dossier.mkdir(parents=True)
                count = charges["selected"]
                points = [dict(step=i, event=f"{game}-{i}", action=[2, -1, -1]) for i in range(1, count+1)]
                chain = digest(game)
                evidence = dict(game=game, events=points, actions=count, last_prefix=digest(points))
                health = dict(game=game, actions=count, chain=chain, evidence=evidence, version=seal["step_health_version"])
                timing = [dict(p, receipt=i*10, diagnosed=i*10+1, reviewed=i*10+2, adjudicated=None, chain=chain)
                          for i, p in enumerate(points, 1)]
                save(dossier/"health.json", health)
                save(dossier/"review-latency.json", report(game, chain, timing, []))
                reflection = dict.fromkeys(("windows", "tails", "computed", "recommendations", "physical_rechecks",
                               "advanced_rechecks", "attempts", "replies", "effective", "first_reads", "unread",
                               "active_unread", "unread_reset_dispatches", "terminal_pending"), 0)
                reflection.update(status="checked", actions=count, outcomes={}, missing_windows=[])
                records = []
                for used, n in ((False, charges["earlier"]), (True, count)):
                    if not n:
                        continue
                    record = dict(charged_actions=n, selected=used, unconfirmed=0)
                    attempts.append(dict(record, complete=used, verifier=digest(seal["verifier"]), traced_actions=n,
                                         proof=digest(evidence) if used else None))
                    records.append(record)
                receipts = dict(actions=count, game=game, last_prefix=evidence["last_prefix"])
                rows.append(dict(game=game, health=health, receipts=receipts, reflection=reflection,
                                 original=dict(attempts=records), review_latency=file_digest(dossier/"review-latency.json")))
            overview = v22_reflection.aggregate([r["reflection"] for r in rows])
            save(checks/"reflection.json", dict(summary=overview, missing=[],
                                                games={r["game"]: r["reflection"] for r in rows}))
            save(checks/"health.json", dict(version=seal["step_health_version"],
                 games={r["game"]: dict(chain=r["health"]["chain"], steps=r["receipts"]["actions"]) for r in rows}))
            save(checks/"review-latency.json", dict(games={r["game"]: r["review_latency"] for r in rows}))
            save(checks/"collection-evidence.json", dict(status="verified", batch=digest(seal), attempts=attempts))
            result = dict(selected=7499, actual=7500, full_horizon=False, lengths=horizon, reflection=overview,
                          step_health=file_digest(checks/"health.json"), review_latency=file_digest(checks/"review-latency.json"),
                          collection_evidence=file_digest(checks/"collection-evidence.json"))
            public_reviews(folder, rows, result, batch, seal)
            from scripts.v22_collection_io import save_health
            seal["health_reference_version"] = 1
            for row in rows:
                row["health_reference"] = save_health(checks/row["game"]/"health.json", row, seal)
                del row["health"]
            save(checks/"collection-evidence.json", dict(status="verified", batch=digest(seal), attempts=attempts))
            result["collection_evidence"] = file_digest(checks/"collection-evidence.json")
            public_reviews(folder, rows, result, batch, seal)
            original = (checks/games[-1]/"health.json").read_bytes()
            (checks/games[-1]/"health.json").write_bytes(original+b" ")
            with self.assertRaisesRegex(ValueError, "replaced game report"):
                public_reviews(folder, rows, result, batch, seal)
            (checks/games[-1]/"health.json").write_bytes(original)
            for name, wrong in (("actual", 7499), ("full_horizon", True), ("step_health", "altered"),
                                ("collection_evidence", "altered"), ("review_latency", "altered")):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    public_reviews(folder, rows, {**result, name: wrong}, batch, seal)
            attempts[0]["traced_actions"] += 1
            save(checks/"collection-evidence.json", dict(status="verified", batch=digest(seal), attempts=attempts))
            result["collection_evidence"] = file_digest(checks/"collection-evidence.json")
            with self.assertRaises(ValueError):
                public_reviews(folder, rows, result, batch, seal)


class MethodReview(unittest.TestCase):
    def test_source_counts_are_never_reused_for_target_denomination(self):
        from scripts.v22_generated_methods import method_totals
        from tests.bench.v22_method_cohort import MethodCohort
        ledger = MethodCohort(["a", "b"])
        report = dict(arms={})
        for i, arm in enumerate(("source", "cold", "sealed"), 1):
            rows = {"a": [dict(used=i, proposed=i, refuted=i)], "b": [dict(payments=2)]}
            for game, (data,) in rows.items():
                if game == "a":
                    with self.assertRaises(ValueError):
                        ledger.add(arm, game, data, dict(generated_methods=rows["b"][0]))
                ledger.add(arm, game, data, dict(generated_methods=data))
                with self.assertRaises(ValueError):
                    ledger.add(arm, game, data, dict(generated_methods=data))
            if arm == "source":
                report["source_generated_methods"] = method_totals(rows)
                with self.assertRaises(ValueError):
                    ledger.verify(report)
            else:
                report["arms"][arm] = dict(solver=dict(generated_methods=method_totals(rows)))
        self.assertEqual(ledger.verify(report)["sealed"]["used"], 3)
        for key in ("totals", "without_largest", "without_largest_gain"):
            altered = deepcopy(report)
            altered["arms"]["sealed"]["solver"]["generated_methods"][key]["used"] += 1
            with self.assertRaises(ValueError):
                ledger.verify(altered)

    def test_raw_publication_and_missing_payment_are_rechecked(self):
        from hashlib import sha256
        import json
        from tempfile import TemporaryDirectory
        from collections import Counter
        from scripts.v22_generated_methods import MethodReview as Replay
        from scripts.v22_receipts import observation, digest
        from tests.bench.v22_method_cohort import recheck_methods
        from unittest.mock import patch
        with TemporaryDirectory() as tmp, patch(
                "scripts.v22_phase_contract.public_reader_contracts", return_value=(True, True, False)) as producer:
            root = Path(tmp)
            def save(name, data):
                target = root/name
                target.parent.mkdir(parents=True, exist_ok=True)
                raw = json.dumps(data).encode()
                target.write_bytes(raw)
                return sha256(raw).hexdigest()
            save("learning/session.json", dict(common_action_version=57, paid_check_version=1,
                                               frozen=False, source_capability_version=1))
            prefix, ledger = digest(["demo"]), Replay()
            key = "c2"
            for i, a in enumerate((0, 7), 1):
                response = dict(state="NOT_FINISHED", full_reset=False, levels_completed=0, win_levels=1,
                                game_id="demo", guid="fresh", action_input=dict(id=a, data={}),
                                available_actions=[7], frame=[[[1]]])
                blob = sha256(json.dumps(response).encode()).hexdigest()
                save("blobs/"+blob, response)
                cmd = [a, -1, -1]
                prefix = digest([prefix, cmd, observation(response)])
                event = dict(event_id="demo-c"+str(i), sequence=i, action=dict(id=a),
                             response_blob=blob, completion="confirmed")
                if a:
                    event.update(before_ref="demo-c1", command_ref=key)
                    args = (i, "demo-c1", "demo-c2", None, cmd, [[1]], response["frame"], False)
                    plan, paid = Replay().simulate(*args)
                    case = ledger.verify(*args, plan, paid)
                    decision = dict(before_ref="demo-c1", command_id=key, paid_check_version=1, action=dict(id=a),
                                    generated_methods=plan, adjacent_effect=dict(version=57))
                    seal = save("decisions/c2.json", decision)
                    check = dict(generated_methods=paid)
                    payment = save("checks/c2.json", check)
                    save("learning/paid-checks/c2.json", dict(version=1, command=key, event="demo-c2",
                           before="demo-c1", response=blob, decision=seal, check=payment))
                    event.update(dispatch=dict(decision_sha256=seal))
                save("events/"+event["event_id"]+".json", event)
            rows = [dict(event="demo-c2", generated_methods=case, method_evidence=ledger.evidence)]
            save("receipts/steps.json", rows)
            receipt = dict(game="demo", last_prefix=prefix, actions=1, protocol=57,
                           generated_methods=Counter()+Counter(case))
            self.assertEqual(recheck_methods(root, root, receipt)["payments"], 1)
            producer.assert_called_once_with(root)
            save("receipts/steps.json", [dict(rows[0], method_evidence={})])
            with self.assertRaises(ValueError):
                recheck_methods(root, root, receipt)
            save("receipts/steps.json", rows)
            save("checks/c2.json", dict(check, other=True))
            with self.assertRaises(ValueError):
                recheck_methods(root, root, receipt)


class ReceiptFiles(unittest.TestCase):
    def test_reopen_all_source_and_target_files_in_order(self):
        from tempfile import TemporaryDirectory
        from scripts.v22_receipts import receipt_evidence
        from tests.bench.v22_transfer_evidence import verify_receipt_files
        with TemporaryDirectory() as tmp:
            checks = Path(tmp)
            directory = checks/"receipts"
            directory.mkdir()
            names = ("steps", "uses", "deletions", "law_history", "handoffs")
            for i, name in enumerate(names):
                (directory/(name+".json")).write_text(f"[{i}]\n")
            receipt = dict(protocol=57, receipt_evidence=receipt_evidence(directory))
            verify_receipt_files(checks, {}, receipt)
            for name in names:
                file = directory/(name+".json")
                original = file.read_bytes()
                file.write_bytes(original+b" ")
                self.assertRaises(ValueError, verify_receipt_files, checks, {}, receipt)
                file.unlink()
                self.assertRaises(FileNotFoundError, verify_receipt_files, checks, {}, receipt)
                other = directory/(name+".saved")
                other.write_bytes(original)
                file.symlink_to(other)
                self.assertRaises(OSError, verify_receipt_files, checks, {}, receipt)
                file.unlink()
                file.write_bytes(original)
                verify_receipt_files(checks, {}, receipt)

    def test_unsealed_v57_needs_a_genuine_older_writer(self):
        from hashlib import sha256
        from unittest.mock import patch
        from tests.bench.v22_transfer_evidence import verify_receipt_files
        old = b"def inspect(): pass"
        new = old+b"\ndef receipt_evidence(directory): pass"
        seal = dict(commit="1"*40, verifier=dict(scripts={"v22_receipts.py": sha256(old).hexdigest()}))
        verify_receipt_files(None, {}, dict(protocol=56))
        with patch("subprocess.check_output", return_value=old):
            verify_receipt_files(None, seal, dict(protocol=57))
            self.assertRaises(ValueError, verify_receipt_files, None, seal, dict(protocol=58))
        with patch("subprocess.check_output", return_value=new):
            self.assertRaises(ValueError, verify_receipt_files, None, seal, dict(protocol=57))
            seal["verifier"]["scripts"]["v22_receipts.py"] = sha256(new).hexdigest()
            self.assertRaises(ValueError, verify_receipt_files, None, seal, dict(protocol=57))


if __name__ == "__main__":
    unittest.main()

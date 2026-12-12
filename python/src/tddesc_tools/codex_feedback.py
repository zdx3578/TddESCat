"""Persist independent window findings and the Codex handoff outside the public run."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
from shlex import join
import sqlite3
from time import time_ns
from uuid import uuid4


TRANSITIONS = {
    "reproduced": ({"claimed"}, "reproduced"),
    "committed": ({"reproduced"}, "committed"),
    "independent_review": ({"committed"}, "awaiting_original"),
    "original_passed": ({"awaiting_original"}, "passed_original"),
    "original_refuted": ({"awaiting_original", "passed_original"}, "discovered"),
    "false_alarm": ({"claimed", "reproduced"}, "dismissed"),
}
ISSUE_FIELDS = {
    "missed_residuals": ("residual_opportunity", "diagnosis_intervention", "窗口漏报已到期的作用"),
    "false_residual_reports": ("unexpected_residual", "diagnosis_intervention", "窗口登记了与独立证据冲突的作用"),
    "duplicate_residual_reports": ("repeated_residual", "diagnosis_intervention", "窗口重复登记同一作用"),
    "missing_interventions": ("ordinary_intervention", "next_window_diagnosis", "窗口缺少原动作"),
    "phase_observation_mismatches": ("phase_observation", "diagnosis_intervention", "逐相位公开观察与原回执不一致"),
    "missing_construction_uses": ("construction_consumer", "settle_construction_consumers!", "窗口漏报已读取的构造用途"),
    "false_construction_uses": ("unexpected_construction_consumer", "settle_construction_consumers!", "窗口用途与事前读取不一致"),
    "missing_construction_lineage": ("construction_lineage", "freeze_construction_use_lineage", "普通派发缺少构造发布谱系"),
}


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def identity(value):
    return sha256(encoded(value).encode()).hexdigest()


def notice_identity(window):
    fields = [window["id"], window["stage"], window.get("record")]
    if window["stage"] == "terminal":
        fields.append(window.get("status"))
    if window.get("end_step") == 0:
        fields.append(window["public"])
    return identity(fields)


def feedback_dir(directory, public):
    directory = directory.resolve()
    public = public.resolve()
    if (directory.is_relative_to(public)
            or (directory / "codex-feedback.sqlite3").resolve().is_relative_to(public)):
        raise ValueError("Codex feedback must be stored outside the original public run")
    return directory


WITNESS_ISSUE = identity(["confirmed_ingestion_witness_identity", "relation_witness!", 1])


def check_original_source(source, game, catalog):
    entry = catalog["games"].get(game)
    if (not entry or source.get("environment") != "official_offline_http" or source.get("game_id") != game
            or source.get("catalog_sha256") != catalog["catalog_sha256"]
            or source.get("game_source_sha256") != entry["source_sha256"]
            or source.get("metadata_sha256") != entry["metadata_sha256"]):
        raise ValueError("Original review needs the pinned public release and matching game metadata")


def new_build_discovery(row, build):
    # A finding on the registered repair is a potential refutation. Keep its
    # claim alive until the independent review checks the actual opportunity.
    return (build and build != row["build"] and build != row["repair"] and
            row["status"] in {"committed", "awaiting_original", "passed_original", "dismissed"})


def check_source_independence(occurrences, repair, stage, window_id, event):
    for source in occurrences:
        # A live or offline audit can have delivered this very failure before
        # the reviewer acts. It must still pass the independent original audit.
        if (stage == "original_refuted" and source.get("build") == repair
                and source["window"] == window_id and source.get("event") == event):
            continue
        if (window_id == source["window"] or event == source.get("event")
                or event.rsplit("-c", 1)[0] == (source.get("event") or "").rsplit("-c", 1)[0]):
            raise ValueError("Original review reused the source occurrence")


def original_opportunity(report, issue, repair, stage, window_id, event):
    """Select one independently checked occurrence of the claimed operation."""
    launch = report.get("supervision", {})
    if launch.get("implementation_commit") != repair or launch.get("launch_identity") != "verified":
        raise ValueError("Original review needs the independently sealed repair build")
    if issue == WITNESS_ISSUE and stage == "original_refuted":
        audit = report.get("ingestion_failure_audit") or {}
        occurrence = audit.get("occurrence") or {}
        if (audit.get("status") != "verified" or occurrence.get("build") != repair
                or occurrence.get("window") != window_id or occurrence.get("event") != event
                or identity([occurrence.get(k) for k in ("contract", "function", "semantic_version")]) != issue):
            raise ValueError("Original refutation needs the same verified ingestion failure")
        return occurrence
    if report.get("audit_status") != "audited_prefix":
        raise ValueError("Original review needs an audited action prefix")
    for window in report["windows"]:
        runtime = window.get("runtime_diagnosis") or {}
        if runtime.get("id") != window_id or event not in runtime.get("adjudicated", ()):
            continue
        action = next((a for a in window["actions"] if a["event"] == event), None)
        if not action or not action.get("audit") or event in runtime["awaiting_ingestion"]:
            continue
        for revision in reversed(runtime["revisions"]):
            if event not in revision.get("adjudicated", ()):
                continue
            checked = action["audit"]
            errors = {field for field in ISSUE_FIELDS if any(
                (item if isinstance(item, str) else item[0]) == event for item in revision.get(field, ()))}
            if issue == WITNESS_ISSUE:
                eligible = bool(checked.get("witness_reuse"))
            else:
                field = next((f for f, (contract, function, _) in ISSUE_FIELDS.items()
                              if identity([contract, function, revision["schema_version"]]) == issue), None)
                if field is None:
                    continue
                if stage == "original_refuted":
                    eligible = field in errors
                elif "residual" in field:
                    raw = action["receipt"]["public"].get("indexed_residuals", {})
                    eligible = bool(raw.get("ids") or checked.get("residuals")) and not any(
                        r["event"] == event for r in revision["unresolved_residuals"])
                elif "construction" in field:
                    coverage = checked.get("construction_use_coverage") or {}
                    eligible = coverage.get("status") == "compared" and bool(coverage.get("expected"))
                else:
                    eligible = field == "missing_interventions" or revision["schema_version"] >= 2
            if eligible and (stage == "original_refuted" or not errors):
                return dict(action=action, revision=revision)
            break
    raise ValueError("No adjudicated opportunity for this defect and requested outcome")


def verify_original_review(report, issue, repair, stage, window_id, event):
    """A requester-supplied report plus its digest is not an independent verdict."""
    submitted = original_opportunity(report, issue, repair, stage, window_id, event)
    from scripts.check_v13_process import check_profile
    from scripts.v14_public_diagnosis_audit import history_review_event
    from scripts.v14_public_prefix import read_public_file
    from scripts.v14_public_validation import audit_game
    from scripts.v14_public_windows import public_action_window_report
    from .isolation import validate_public_access

    public = Path(report["public"])
    if not public.is_absolute():
        raise ValueError("Original review needs an absolute public evidence directory")
    # Window reports also cover diagnostics and archived copies. Apply the
    # native admission and unrestricted campaign checks before closing a repair.
    validate_public_access(json.loads(read_public_file(public, "native-access.json")[0]), public=public)
    game = history_review_event(public, event)["version_refs"]["game"]
    check_profile(public / "agent.toml", game)
    catalog = Path(__file__).resolve().parents[3] / "config/official-public25-sources.json"
    check_original_source(json.loads(read_public_file(public, "arc-source.json")[0]), game, json.loads(catalog.read_bytes()))
    audited = public_action_window_report(public, audit_game)
    actual = original_opportunity(audited, issue, repair, stage, window_id, event)
    fixed = ("implementation_commit", "implementation_status", "execution_mode", "learning_build",
             "solver_source_sha256", "native_access_sha256", "arc_source_sha256", "config_sha256")
    if any(report["supervision"].get(k) != audited["supervision"][k] for k in fixed):
        raise ValueError("Review changed the sealed implementation or release")
    if identity(actual) != identity(submitted):
        raise ValueError("Review changed the independently checked operation or outcome")


class FeedbackLedger:
    def __init__(self, directory):
        self.directory = Path(directory)

    @contextmanager
    def transaction(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.directory / "codex-feedback.sqlite3", timeout=1)
        db.row_factory = sqlite3.Row
        try:
            db.executescript("""
                PRAGMA foreign_keys = ON;
                CREATE TABLE IF NOT EXISTS notices (
                    sequence INTEGER PRIMARY KEY, key TEXT UNIQUE NOT NULL,
                    consumer TEXT, body TEXT NOT NULL, at_ns INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS issues (
                    id TEXT PRIMARY KEY, version INTEGER NOT NULL, generation INTEGER NOT NULL,
                    status TEXT NOT NULL, build TEXT, repair TEXT, consumer TEXT, claim TEXT UNIQUE
                );
                CREATE TABLE IF NOT EXISTS occurrences (
                    issue TEXT NOT NULL REFERENCES issues(id),
                    notice INTEGER NOT NULL REFERENCES notices(sequence),
                    body TEXT NOT NULL, PRIMARY KEY (issue, notice, body)
                );
                CREATE TABLE IF NOT EXISTS history (
                    sequence INTEGER PRIMARY KEY, issue TEXT NOT NULL REFERENCES issues(id),
                    version INTEGER NOT NULL, generation INTEGER NOT NULL, status TEXT NOT NULL,
                    consumer TEXT, fingerprint TEXT, evidence TEXT NOT NULL, at_ns INTEGER NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS feedback_repeated_record
                    ON history(issue, version, generation, fingerprint) WHERE fingerprint IS NOT NULL;
                CREATE TABLE IF NOT EXISTS cursors (consumer TEXT PRIMARY KEY, sequence INTEGER NOT NULL);
            """)
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def _history(db, row, status, evidence, fingerprint=None):
        db.execute("""
            INSERT INTO history(issue,version,generation,status,consumer,fingerprint,evidence,at_ns)
            VALUES(?,?,?,?,?,?,?,?)
        """, (row["id"], row["version"], row["generation"], status,
              row["consumer"], fingerprint, encoded(evidence), time_ns()))

    def publish(self, window, sources, *, consumer=None):
        key = notice_identity(window)
        with self.transaction() as db:
            previous = db.execute("SELECT sequence FROM notices WHERE key=?", (key,)).fetchone()
            if previous:
                return previous["sequence"]
            sequence = db.execute("""
                INSERT INTO notices(key,consumer,body,at_ns) VALUES(?,?,?,?)
            """, (key, consumer, encoded(window), time_ns())).lastrowid
            for issue in sources:
                number = identity([issue[k] for k in ("contract", "function", "semantic_version")])
                build = issue.get("build")
                row = db.execute("SELECT * FROM issues WHERE id=?", (number,)).fetchone()
                if row is None:
                    db.execute("INSERT INTO issues VALUES(?,1,0,'discovered',?,NULL,NULL,NULL)", (number, build))
                    row = db.execute("SELECT * FROM issues WHERE id=?", (number,)).fetchone()
                    self._history(db, row, "discovered", issue)
                elif new_build_discovery(row, build):
                    if not any(json.loads(r["body"]).get("build") == build for r in db.execute(
                            "SELECT body FROM occurrences WHERE issue=?", (number,))):
                        db.execute("""
                            UPDATE issues SET version=version+1, generation=0, status='discovered',
                                build=?, repair=NULL, consumer=NULL, claim=NULL WHERE id=?
                        """, (build, number))
                        row = db.execute("SELECT * FROM issues WHERE id=?", (number,)).fetchone()
                        self._history(db, row, "reopened", issue)
                db.execute("INSERT OR IGNORE INTO occurrences VALUES(?,?,?)", (number, sequence, encoded(issue)))
            return sequence

    def has_notice(self, window):
        if not (self.directory / "codex-feedback.sqlite3").is_file():
            return False
        key = notice_identity(window)
        with self.transaction() as db:
            return db.execute("SELECT 1 FROM notices WHERE key=?", (key,)).fetchone() is not None

    def pending(self, consumer=None, *, after=None, acknowledge=None):
        if (after is not None and after < 0) or (acknowledge is not None and (consumer is None or acknowledge < 0)):
            raise ValueError("Invalid consumer cursor")
        with self.transaction() as db:
            previous = db.execute("SELECT sequence FROM cursors WHERE consumer=?", (consumer,)).fetchone()
            cursor = previous["sequence"] if previous else 0
            latest = db.execute("""
                SELECT COALESCE(MAX(sequence),0) FROM notices WHERE consumer IS NULL OR consumer=?
            """, (consumer,)).fetchone()[0]
            if acknowledge is not None:
                if acknowledge > latest:
                    raise ValueError("Consumer cursor exceeds its last durable notice")
                cursor = max(acknowledge, cursor)
                db.execute("INSERT OR REPLACE INTO cursors VALUES(?,?)", (consumer, cursor))
            notices = db.execute("""
                SELECT sequence,body,at_ns FROM notices WHERE sequence>? AND (consumer IS NULL OR consumer=?)
                ORDER BY sequence
            """, (cursor if after is None else after, consumer))
            queues = []
            for row in db.execute("""
                SELECT * FROM issues WHERE status='discovered' OR consumer=? ORDER BY rowid
            """, (consumer,)):
                sources = db.execute("SELECT notice,body FROM occurrences WHERE issue=? ORDER BY notice", (row["id"],))
                occurrences = [dict(sequence=r["notice"], **json.loads(r["body"])) for r in sources]
                queues.append(dict(row, occurrences=occurrences))
            return dict(consumer=consumer, cursor=cursor, latest=latest, issues=queues,
                        notices=[dict(sequence=r["sequence"], at_ns=r["at_ns"], **json.loads(r["body"])) for r in notices])

    def claim(self, issue, consumer, *, version=None, replace_generation=None):
        if not consumer.strip():
            raise ValueError("A claim needs a persistent execution session identity")
        with self.transaction() as db:
            row = db.execute("SELECT * FROM issues WHERE id=?", (issue,)).fetchone()
            if row is None or (version is not None and version != row["version"]):
                raise ValueError("Unknown or superseded feedback issue")
            if row["consumer"] == consumer and replace_generation is None and row["status"] != "discovered":
                return dict(row)
            if row["status"] == "discovered":
                status = "claimed"
            elif (version == row["version"] and replace_generation == row["generation"]
                  and row["status"] in {"claimed", "reproduced", "committed", "awaiting_original"}):
                status = row["status"]
            else:
                raise ValueError("Feedback already has a current claimant or is closed")
            return dict(self._grant_claim(db, issue, consumer, status))

    def _grant_claim(self, db, issue, consumer, status):
        token = uuid4().hex
        db.execute("""
            UPDATE issues SET generation=generation+1, status=?, consumer=?, claim=? WHERE id=?
        """, (status, consumer, token, issue))
        row = db.execute("SELECT * FROM issues WHERE id=?", (issue,)).fetchone()
        self._history(db, row, "claimed", dict(receipt=token))
        return row

    def claim_next(self, consumer):
        """Resume unfinished repair work or atomically claim the oldest routed issue."""
        if not isinstance(consumer, str) or not consumer.strip():
            raise ValueError("A claim needs a persistent execution session identity")
        with self.transaction() as db:
            # The discovery or reopen record carries the same evidence as its
            # originating occurrence. An old build can still report afterward.
            row = db.execute("""
                WITH version_notices AS (
                    SELECT h.issue, h.version, MIN(o.notice) AS first_notice
                    FROM history h JOIN occurrences o ON o.issue=h.issue AND o.body=h.evidence
                    WHERE h.status IN ('discovered','reopened')
                    GROUP BY h.issue, h.version
                )
                SELECT i.*, v.first_notice
                FROM issues i JOIN version_notices v ON v.issue=i.id AND v.version=i.version
                JOIN occurrences o ON o.issue=i.id AND o.notice>=v.first_notice
                    AND json_extract(o.body,'$.build') IS i.build
                JOIN notices n ON n.sequence=o.notice
                WHERE (i.consumer=? AND i.status IN ('claimed','reproduced'))
                   OR (i.status='discovered' AND (n.consumer IS NULL OR n.consumer=?))
                ORDER BY i.status='discovered', n.sequence, i.rowid
                LIMIT 1
            """, (consumer, consumer)).fetchone()
            if row is None:
                return None
            first_notice = row["first_notice"]
            if row["status"] == "discovered":
                row = self._grant_claim(db, row["id"], consumer, "claimed")
            result = dict(row)
            result.pop("first_notice", None)
            sources = db.execute("""
                SELECT o.notice,o.body FROM occurrences o JOIN notices n ON n.sequence=o.notice
                WHERE o.issue=? AND o.notice>=? AND json_extract(o.body,'$.build') IS ?
                  AND (n.consumer IS NULL OR n.consumer=?)
                ORDER BY o.notice,o.body
            """, (row["id"], first_notice, row["build"], consumer))
            result["occurrences"] = [dict(sequence=r["notice"], **json.loads(r["body"])) for r in sources]
            return result

    def record(self, claim, evidence):
        stage = evidence.get("stage")
        if stage not in TRANSITIONS or not isinstance(evidence.get("evidence"), dict) or not evidence["evidence"]:
            raise ValueError("A feedback transition needs a supported stage and evidence")
        result = self._record(claim, evidence)
        if isinstance(result, dict):
            return result
        # The full audit can take longer than a feedback writer's lock timeout.
        # Recheck the claim, stage, sources and exact report bytes after it.
        verify_original_review(*result)
        return self._record(claim, evidence, reviewed=True)

    def _record(self, claim, evidence, *, reviewed=False):
        stage = evidence["stage"]
        with self.transaction() as db:
            row = db.execute("SELECT * FROM issues WHERE claim=?", (claim,)).fetchone()
            if row is None:
                raise ValueError("Unknown or superseded feedback claim")
            if evidence.get("version") != row["version"]:
                raise ValueError("Feedback record needs the current task version")
            fingerprint = identity(evidence)
            duplicate = db.execute("""
                SELECT sequence,status,at_ns FROM history
                WHERE issue=? AND version=? AND generation=? AND fingerprint=?
            """, (row["id"], row["version"], row["generation"], fingerprint)).fetchone()
            if duplicate is not None:
                return dict(duplicate)
            before, status = TRANSITIONS[stage]
            if row["status"] not in before:
                raise ValueError("Feedback stage does not follow the current state")
            repair = row["repair"]
            if stage == "committed":
                repair = evidence.get("commit")
                functions = evidence["evidence"].get("functions")
                if (not isinstance(repair, str) or not re.fullmatch(r"[a-f0-9]{40}", repair) or repair == row["build"]
                        or not isinstance(functions, list) or not functions
                        or any(not isinstance(name,str) or not name.strip() for name in functions)):
                    raise ValueError("A source repair needs its commit and changed functions")
            if stage in {"independent_review", "original_passed", "original_refuted"}:
                report_path = evidence["evidence"].get("report")
                if not isinstance(report_path, str) or not Path(report_path).is_absolute() or evidence.get("commit") != repair:
                    raise ValueError("A review needs a report tied to the recorded repair")
                report_raw = Path(report_path).read_bytes()
                if sha256(report_raw).hexdigest() != evidence["evidence"].get("sha256"):
                    raise ValueError("Review report differs from its verified digest")
            if stage in {"original_passed", "original_refuted"}:
                original_result = evidence["evidence"]
                window_id = original_result.get("window")
                event = original_result.get("event")
                if (not isinstance(window_id, str) or not re.fullmatch(r"[0-9a-f]{64}", window_id)
                        or not isinstance(event, str) or not re.fullmatch(r"e-[a-f0-9]{16}-c[0-9]{9,}", event)
                        or original_result.get("qualification") is not True):
                    raise ValueError("Original review needs the confirmed event and qualified window")
                sources = db.execute("SELECT body FROM occurrences WHERE issue=?", (row["id"],))
                check_source_independence((json.loads(r[0]) for r in sources), repair, stage, window_id, event)
                if not reviewed:
                    return json.loads(report_raw), row["id"], repair, stage, window_id, event
            db.execute("UPDATE issues SET status=?,repair=? WHERE id=?", (status, repair, row["id"]))
            self._history(db, row, stage, evidence, fingerprint)
            return dict(db.execute("SELECT sequence,status,at_ns FROM history WHERE sequence=last_insert_rowid()").fetchone())


def window_findings(window, revision, *, public, build, semantic_version, reproduction):
    actions = {a["event"]: a for a in window["actions"]}
    failures = []
    for field, (contract, function, expected) in ISSUE_FIELDS.items():
        for item in revision.get(field, ()):
            event = item if isinstance(item, str) else item[0]
            action = actions[event]
            source = dict(contract=contract, function=function, semantic_version=semantic_version,
                          expected=expected, observed=item, build=build, public=str(public),
                          window=window["id"], record=revision["record"], event=event,
                          step=action["step"], command=action["command"], before=action["before"],
                          response_sha256=action["response"], cutoff=revision.get("publication"),
                          reproduction=reproduction, adjacent_check="同窗可读且已报告的作用须保持通过，未裁决项保持待判")
            failures.append(source)
    return failures


def publish_ingestion_failure(ledger, audit, *, consumer=None):
    if audit.get("status") == "verified":
        return ledger.publish(audit["notice"], [audit["occurrence"]], consumer=consumer)
    return None


def original_notifications(public, report):
    """Replay only supervisor files belonging to the audited public prefix."""
    from scripts.v14_public_prefix import public_blob
    from .window_observer import WINDOW_SIZE, notice_projection, saved_notice_paths, saved_window_notice

    actions = {a["step"]: a["event"] for w in report["windows"] for a in w["actions"]}
    resets = {r["event"] for r in report.get("confirmed_resets", ())}
    publications = {revision["record"]:revision["publication"]["manifest"] for w in report["windows"]
                    for revision in (w.get("runtime_diagnosis") or {}).get("revisions", ())}
    saved = []
    for path in saved_notice_paths(public):
        notice, original = saved_window_notice(public, path)
        start, end = original["start_step"], original["end_step"]
        if end > len(actions):
            # A running solver may have published more since this snapshot.
            continue
        if end == 0:
            if not resets and report.get("confirmed_ordinary") is None:
                continue
            if start != 0 or original["first_event"] != original["last_event"] or (
                    original["last_event"] is not None and original["last_event"] not in resets):
                raise ValueError("Unexpected startup notification")
        elif (start != (end-1)//WINDOW_SIZE*WINDOW_SIZE+1 or actions.get(start) != original["first_event"]
              or actions.get(end) != original["last_event"] or
              notice["kind"] == "transport" and end % WINDOW_SIZE):
            raise ValueError("A supervisor notification escaped the audited action prefix")
        if notice["kind"] == "committed" and end:
            manifest = publications.get(notice["record"])
            if manifest is None:
                continue
            observed = notice.get("observation_manifest")
            if observed is not None:
                # Before publication tracking, the supervisor could observe
                # this record at a later head. Verify that exact ancestry.
                while observed != manifest:
                    if observed is None:
                        raise ValueError("A notification lost its original cognitive publication")
                    head = json.loads(public_blob(public, observed))
                    if (head.get("self_diagnosis") or {}).get("record") != notice["record"]:
                        raise ValueError("A notification changed its cognitive publication")
                    observed = head["parent"]
        saved.append((end, ("transport","committed","terminal").index(notice["kind"]),
                      int(bool(original.get("revision"))), notice_projection(public, notice)))
    return [row[-1] for row in sorted(saved,key=lambda row:row[:3])]


def project_window_report(directory, report, *, consumer=None):
    public = Path(report["public"])
    ledger = FeedbackLedger(feedback_dir(Path(directory), public))
    supervision = report.get("supervision", {})
    build = supervision.get("implementation_commit") or supervision.get("solver_source_sha256")
    reproduction = join(["python", "-m", "scripts.v14_public_validation", "windows", "--public", str(public)])
    for original in original_notifications(public, report):
        if not ledger.has_notice(original):
            ledger.publish(original, (), consumer=consumer)
    for window in report["windows"]:
        runtime = window.get("runtime_diagnosis")
        if runtime is None:
            continue
        boundary = dict(id=runtime["id"], public=str(public), stage=runtime["state"],
                        end_step=window["end"], event=window["actions"][-1]["event"])
        if runtime["state"] not in {"committed", "observed_transport", "observed_terminal"}:
            ledger.publish(boundary, (), consumer=consumer)
        for revision in runtime["revisions"]:
            findings = window_findings(dict(window, id=runtime["id"]), revision, public=public,
                                       build=build, semantic_version=revision.get("schema_version", 1),
                                       reproduction=reproduction)
            ledger.publish(dict(boundary, stage="independent_audit", record=revision["record"]), findings, consumer=consumer)
    publish_ingestion_failure(ledger, report.get("ingestion_failure_audit", {}), consumer=consumer)
    return ledger

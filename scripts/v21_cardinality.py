"""Check a scalar predicate boundary from independently rebuilt public pixels."""
from functools import lru_cache
import json

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from scripts.v21_cardinality_gates import audit_refusals, gate_version
from tests.bench.v21_handler_replay import CONDITIONS, decide, reference_reply
from tests.bench.v21_join_replay import digest, source_table


def stamped(record, field="definition"):
    body = record.copy()
    uid = body.pop(field)
    require(uid == digest(body), "Changed cardinality definition")
    return uid


class ProfileSources:
    def __init__(self, public):
        self.public = public
        self.lookup = lru_cache(maxsize=64)(self.read)

    def read(self, scope, d):
        require(len(scope) == 5 and scope[0] == "visible-frame" and scope[2] == "components-exact"
                and scope[3].startswith("color-support-") and scope[4] == "before" and type(d) is int
                and d in (4, 8), "Invalid public component domain")
        event = json.loads((self.public / "events" / (scope[1] + ".json")).read_bytes())
        require(event["event_id"] == scope[1] and event["completion"] == "confirmed", "Missing confirmed frame")
        frame = public_response(self.public, event)["frame"][-1]
        subject, (edges, a), (colors, b) = source_table(frame, list(scope), d)
        adjacent = {target: uid for (who, target), uid in edges.items() if who == subject}
        groups = {}
        for (role, c), uid in colors.items():
            if role in adjacent:
                ref = adjacent[role]
                groups.setdefault(c, []).append(dict(key=[role], ref=ref, roots=sorted([ref, uid])))
        for proofs in groups.values():
            proofs.sort(key=lambda p: p["ref"])
        return subject, len(adjacent), [a, b], groups

    def support(self, scope, d, pigment):
        who, scanned, closure, by_color = self.lookup(tuple(scope), d)
        require(type(pigment) is int and pigment in range(16), "Invalid pigment")
        operand = dict(scope=list(scope), d=d, who=who, pigment=pigment)
        return dict(operand=operand, scanned=scanned, closure=closure, rows=dict(
            proofs=by_color.get(pigment, []), closed=True))

    def check(self, entry):
        o = entry["operand"]
        material = self.support(o["scope"], o["d"], o["pigment"])
        require(digest(entry) == digest(material), "Unproved role, colour, count or closure")
        return len(material["rows"]["proofs"])

    def pair(self, pair):
        k, n = self.check(pair["source"]), self.check(pair["anchor"])
        a, b = (pair[key]["operand"] for key in ("source", "anchor"))
        require(all(a[key] == b[key] for key in ("d", "pigment")) and n == 1
                and pair["reader"] in ("distinct_count", "count_guard_pattern")
                and digest(pair["answers"]) == digest([k > 0, k == n])
                and digest(pair["conditions"]) == digest(CONDITIONS[:2]), "Different consumer or threshold")
        return k


def check_clauses(code):
    tests = {"closed", "numeric", "unbounded", "lower_met", "past_limit", "unread", "can_wake"}
    reachable = {len(code)}
    require(code, "Empty decision")
    for i in range(len(code), 0, -1):
        c = code[i - 1]
        a, b = c["left"], c["right"]
        require(i in reachable and set(c) == {"test", "left", "right"} and type(a) is type(b) is int,
                "Unreachable or malformed decision")
        if c["test"] in tests:
            require(0 < a < i and 0 < b < i and a != b, "Invalid control flow")
            reachable.update((a, b))
        else:
            require(c["test"] in ("yes", "no", "more", "wait", "unknown") and a == b == 0, "Wrong result type")


def verify_failures(failures, pair):
    proofs = pair["source"]["rows"]["proofs"]
    # Different repeated-key examples exercise separate proof duties.
    # The measured graph itself has a single two-premise proof per key.
    rejected = [("insert", "first"), ("insert", "replace"), ("remove", "ignore"), ("remove", "all"),
                ("close", "keep"), ("measure", "occurrences"), ("measure", "proof_count")]
    require([(r["field"], r["name"]) for r in failures] == rejected, "Omitted handler edit evidence")
    for row in failures:
        require(row["index"] == 1, "Wrong first counterexample")
        if row["field"] == "insert":
            require(row["phase"] == "contract" and row["counter"] == dict(event="add", size=3),
                    "Missing alternative proof challenge")
        elif row["name"] == "proof_count":
            require(row["phase"] == "contract" and row["counter"] == dict(event="read", count=2),
                    "Incorrect repeated-key count")
        else:
            origin = min(r for p in proofs for r in p["roots"])
            expected = dict(event="withdraw", source=origin)
            if row["field"] == "measure":
                expected["count"] = len(proofs) - 1
            require(row["phase"] == "prefix" and row["counter"] == expected, "Incorrect real deletion")


def verify_program(method, pair, rejected):
    stamped(method)
    op = method["operation"]
    expected = dict(name="decide_rows", role="range", unit="row-judgment", version=1, comparison="none",
                    program=dict(fields=["past"], fixed=["lower", "numeric"], unread=[], values=[1, False]),
                    clock="command", frame="subject", phase="before", uses=["filter"])
    require(method["version"] == 1 and method["extra"] == ["past"] and op == dict(
        dimension=expected, arguments=["name", "range", "natural"], answer="truth",
        exit="truth", mode="read"), "Changed read authority or discriminating parameter")
    require(method["derivations"] == [dict(pattern="(count_interval ?#0 i1 ?#1 i0)", left=["$0", "i0"],
            right=["$0", "i2"], sorts=["Integer", "Integer"])], "Predicates were not recovered")
    proofs = pair["source"]["rows"]["proofs"]
    require(len(proofs) > 1 and pair["answers"] == [True, False] and len(pair["anchor"]["rows"]["proofs"]) == 1,
            "No first failed common truth")
    core = [dict(selected=[], core=[dict(kind="equality", ports=[1, 2], allowed=[], breakers=[])],
                 deletion=[dict(omitted=1, assignment=["yes", "no"])], cut=[])]
    require(method["prior"] == core and method["deletions"] == [dict(name="past", rounds=core)],
            "Missing deletion witness")
    a, b = proofs[:2]
    require(a["key"] != b["key"] and a["ref"] not in b["roots"] and method["summary"] == dict(
        fields=["members"], cut=a["ref"], second=b["ref"], classes=[1, 2]), "Spurious withdrawal distinction")
    program = method["program"]
    stamped(program)
    require(program["version"] == 1 and program["plan"] == dict(
        insert="union", remove="dependent", close="reopen", measure="distinct")
        and sorted(program["conditions"], key=digest) == sorted(CONDITIONS[:2], key=digest),
        "Wrong update or predicate domain")
    code = program["code"]
    check_clauses(code)
    # 0, 1 and >=2 are the complete classes of both bounded consumers.
    for i, c in enumerate(CONDITIONS[:2]):
        for n in range(4):
            for phase in ("read", "wake", "gap", "end"):
                require(decide(code, c, n, phase) == reference_reply(i, n, phase), "Invalid handler")
    require(rejected, "No generation path")
    tested = set()
    for r in rejected:
        check_clauses(r["code"])
        w = r["witness"]
        c, n, phase = w["c"], w["n"], w["phase"]
        flags = [phase == "end", False, c["past"] == 0, n >= c["lower"], 0 < c["past"] <= n,
                 phase == "read", phase == "wake"]
        require(phase in ("read", "wake", "gap", "end") and type(n) is int and n >= 0 and
                digest(w["args"]) == digest(flags) and tuple(flags) not in tested, "Unbound synthesis feature")
        tested.add(tuple(flags))
        require(w["c"] in CONDITIONS[:2] and decide(r["code"], w["c"], w["n"], w["phase"])
                == r["actual"] != w["reply"] == reference_reply(CONDITIONS.index(w["c"]), w["n"], w["phase"]),
                "Missing or spurious decision conflict")
    return method["definition"]


def verify_uses(pair, uses):
    o = pair["source"]["operand"]
    count = len(pair["source"]["rows"]["proofs"])
    args = [o["d"], o["who"], o["pigment"]]
    expected = [dict(args=["neighbor-pigment", args, c["past"]], seen=min(count, i + 1),
                     complete=count <= i, truth=pair["answers"][i]) for i, c in enumerate(CONDITIONS[:2])]
    require(digest(uses) == digest(expected), "Changed predicate, prefix or reply")


def verify_cut(source, cut):
    paths = source["rows"]["proofs"]
    require(len(paths) > 1, "No distinct support to retain")
    reduced = {tuple(p["key"]) for p in paths if paths[0]["ref"] not in p["roots"]}
    require(cut == dict(removed=paths[0]["ref"], retained=paths[1]["ref"], remaining=len(reduced),
                        restored=len(paths)) and len(reduced) == len(paths) - 1, "Wrong restored support")


def check_retraction(sample, cut):
    events = {r["event"] for r in sample["roots"]}
    if cut["reason"] == "group":
        require(cut["ref"] in events, "Foreign group source")
        return
    refs = events.union(r["group"] for r in sample["roots"])
    for field in ("source", "anchor"):
        support = sample["pair"][field]
        refs.update(support["closure"])
        for p in support["rows"]["proofs"]:
            refs.update(p["roots"])
    require(cut["reason"] == "invalid" and cut["ref"] in refs, "Unrelated profile withdrawal")


class CardinalityAudit:
    """Replay authorizations from prior serialized gate inputs only."""

    def __init__(self, session, public):
        version = session.get("cardinality_request_version", 0)
        require(type(version) is int and (version == 0 or version == session.get("member_revision_version") == 1),
                "Unknown cardinality protocol")
        self.enabled = version == 1
        self.gates = gate_version(session)
        self.refusals = []
        self.frames = ProfileSources(public)
        self.history = []
        self.events = []

    def check_sample(self, sample, stage, sources, seq, window):
        require(sample["stage"] == stage and sample["parents"] == [h["seal"] for h in self.history]
                and sample["window"] == window and type(sample["order"]) is int and sample["order"] == seq,
                "Changed profile transaction")
        gate = list(map(tuple, sample["gate"]))
        require(gate and gate == sorted(set(gate)) and all(len(t) == 2 for t in gate)
                and all(tuple(t) in gate for t in sample["operands"]), "Changed guard gate")
        roots = []
        for ref in sorted({event for row in gate for event in row}):
            require(ref in sources and sources[ref][0] and 0 < sources[ref][1] < seq,
                    "Unconfirmed count input or label")
            group, order = sources[ref]
            roots.append(dict(event=ref, group=group, order=order))
        require(digest(roots) == digest(sample["roots"])
                and all(sources[u][1] < sources[v][1] for u, v in gate), "Changed comparison origins")
        for history in self.history:
            old = history["sample"]
            require(all(r["order"] > old["order"] for r in roots)
                    and not {r["group"] for r in roots}.intersection(r["group"] for r in old["roots"]),
                    "No new independent confirmation")
        pair = sample["pair"]
        require([t[0] for t in sample["operands"]] == [pair[k]["operand"]["scope"][1]
                for k in ("source", "anchor")], "Different comparison operands")
        for before, label in gate:
            record = json.loads((self.frames.public / "events" / (label + ".json")).read_bytes())
            require(record["event_id"] == label and record["before_ref"] == before, "Broken label predecessor")
        count = self.frames.pair(pair)
        require(count > 1, "No expressiveness conflict")
        if stage == "discover":
            require(sample["uses"] is None, "Immediate self-authorization")
        else:
            verify_uses(pair, sample["uses"])

    def accept(self, event, dispatch, settlement, sources):
        review = settlement.get("review")
        if not self.enabled:
            require(not any("cardinality" in d for d in (dispatch, settlement, review or {}))
                    and "cardinality_update" not in settlement, "Unexpected profile work")
            return
        seq = event["sequence"]
        require(review is not None and "cardinality" in review and "cardinality" in dispatch
                and dispatch["cardinality"] == settlement["cardinality"], "Missing count acquisition window")
        early, late = dispatch["cardinality"], review["cardinality"]
        parents = [h["seal"] for h in self.history]
        require(all(type(r["version"]) is int and r["version"] == 1 and r["parents"] == parents
                    for r in (early, late)), "Unclipped ancestor list")
        if early != late:
            require(early["sample"] is None and not review["replayed"] and review["ordinary"],
                    "Changed frozen count evidence")
        refusals = audit_refusals(self, event, dispatch, review, sources)
        stage = ("discover", "verify", "use")[len(parents)]
        sample = late["sample"]
        window = "dispatch" if early["sample"] is not None else "review"
        update, charge = settlement["cardinality_update"], settlement["counters"]
        for w, view in ((dispatch, early), (review, late)):
            counts = w["counters"]
            for key in ("discover", "verify", "use"):
                require(counts.get("profile_" + key, 0) == int(view["sample"] is not None and key == stage),
                        "Unpaid or duplicate profile comparison")
            require(counts.get("profile_trial_ns", 0) <= counts.get("profile_screen_ns", 0)
                    and counts.get("profile_rejected_gates", 0) <= counts.get("profile_batches", 0)
                    and counts.get("profile_blocked", 0) + int(view["sample"] is not None) <=
                    counts.get("profile_split", 0) + counts.get("profile_same", 0), "Inconsistent scalar work")
        require(charge.get("profile_skipped_common", 0) == (charge.get("profile_same", 0) if parents else 0),
                "Unaccounted common profile use")
        require(0 <= charge["profile_settlement_ns"] <= charge["settlement_ns"]
                and 0 <= charge["profile_settlement_bytes"] <= charge["settlement_bytes"],
                "Uncharged cardinality settlement")
        if sample is not None:
            self.check_sample(sample, stage, sources, seq, window)
        status = update["status"]
        if status == "withdrawn":
            require(self.history and stage in ("verify", "use"), "No method to revoke")
            revoked = [h for h in self.history if h["seal"] == update["origin"]]
            require(len(revoked) == 1, "Missing profile to revoke")
            check_retraction(revoked[0]["sample"], update["cut"])
            self.history.clear()
        elif sample is None:
            require(status == "empty", "Unexpected cardinality change")
        elif event["action"]["id"] not in range(1, 7):
            require(status == "isolated", "Imputed isolated count source")
        elif status in ("invalid", "unresolved"):
            if status == "invalid":
                check_retraction(sample, update["cut"])
            else:
                require(stage == "discover" and update["reason"], "Invalid acquisition failure")
        elif stage == "use":
            require(status == "used" and update["method"] == self.history[0]["method"]["definition"],
                    "Delivered method is not the one approved")
        else:
            entry = update["entry"]
            stamped(entry, "seal")
            require(digest(entry["sample"]) == digest(sample) and entry["event"] == event["event_id"],
                    "Different profile at generation")
            verify_cut(sample["pair"]["source"], entry["cut"])
            if stage == "discover":
                require(status == "candidate", "Missing invention")
                build = update["generation"]
                verify_program(entry["method"], sample["pair"], build["rejected"])
                verify_failures(build["failures"], sample["pair"])
                require(entry["regions"] == [dict(lower=2, past=0)], "Incorrect disagreement domain")
            else:
                require(entry["regions"] is None and status == "approved" and update["generation"] is None and
                        entry["method"] == self.history[0]["method"]["definition"], "Unrelated count admission")
            self.history.append(entry)
        self.refusals.extend(refusals)
        if status != "empty":
            self.events.append(dict(order=seq, stage=stage, status=status, window=window if sample else None))

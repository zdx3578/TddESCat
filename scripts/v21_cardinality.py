"""Check a scalar predicate boundary from independently rebuilt public pixels."""
from functools import lru_cache
import json

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v21_handler_replay import CONDITIONS, decide, reference_reply
from tests.bench.v21_join_replay import digest, source_table


def stamped(record):
    body = record.copy()
    uid = body.pop("definition")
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

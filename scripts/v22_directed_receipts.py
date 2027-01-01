"""Re-read a directed ballot and its independent endpoint from public data."""
from __future__ import annotations

import math
import struct

import numpy as np

from scripts.v22_operational import action, digest, require


def configuration(settings):
    require(type(settings) is dict and set(settings) == {"numerical", "goal", "structural", "readers", "work"}
            and all(type(settings[k]) is bool for k in ("numerical", "goal", "structural"))
            and all(type(settings[k]) is int and settings[k] > 0 for k in ("readers", "work")),
            "wrong directed controls")
    return settings


def unsigned(row, key="seal"):
    return {k: v for k, v in row.items() if k != key}


def submitted(header, order, arb):
    """Validate the supplier independently of the full source-round replay."""
    from scripts.v21_source_routes import supplier
    candidates = [(i, p) for i, p in enumerate(arb["candidates"], 1) if "reverse_probe" in p]
    cuts = [r for r in (arb.get("source_replay") or {}).get("contrasts", []) if r["source"] == "reverse_experiment"]
    require(len(candidates) == len(cuts) == int(header["status"] == "proposed"), "wrong owner count")
    selected = order["selected"]
    require(list(action(arb["choice"]["action"])) == selected, "wrong directed selection")
    if not candidates:
        require(order["question"] is None and order["without"] == selected and
                not any(order[k] for k in ("served", "ranked", "changed", "changed_question")),
                "unoffered service")
        return
    (index, p), = candidates
    cut, = cuts
    q = p["question"]
    probe = p["reverse_probe"]
    target = header["target"]
    require(supplier(p) == "reverse_experiment" and p["ready"] is True and probe["before"] == header["before"]
            and probe["seal"] == digest(header) and probe["binding"] == target["binding"]
            and probe["problem"] == target["scope"] and probe["command"] == header["recommendation"]
            and cut["removed"] == [index] and order["question"] == q, "wrong prospective binding")
    replay = cut["replay"]["choice"]
    other = list(action(replay["action"]))
    require(order["ranked"] is (q in arb["ranking_ready"]) and order["served"] is (q in arb["served"])
            and (not order["served"] or selected == probe["command"] and q in arb["ready"])
            and order["without"] == other and order["changed"] is cut["changed_command"] is (other != selected)
            and order["changed_question"] is cut["changed_question"] is (arb["choice"]["question"] != replay["question"]),
            "changed directed admission")


def probability(value):
    require(type(value) is str and len(value) == 64 and set(value) <= {"0", "1"}, "bad score encoding")
    p, = struct.unpack(">d", int(value, 2).to_bytes(8, "big"))
    require(math.isfinite(p) and 0 <= p <= 1, "invalid probability")
    return p


def rankings(header):
    preds = header["predictions"]
    menu = [c for c in header["menu"] if c[0] != 7]
    require([r["cmd"] for r in preds] == menu and menu == sorted(menu) and
            len(menu) == len({tuple(c) for c in menu}) == len(header["scores"]), "changed candidate domain")
    tiers, scores = [], []
    for row in preds:
        pos, neg, status = row["pos"], row["neg"], row["goal"]
        disputed = pos > 0 and neg > 0
        expected = None if disputed or pos + neg == 0 else pos > 0
        require(all(type(n) is int and n >= 0 for n in (pos, neg, row["open"], row["version"]))
                and row["disputed"] is disputed and row["prediction"] is expected
                and (status == "disabled") is (not header["options"]["goal"])
                and (status != "guaranteed_in_family" or pos and not neg and not row["open"])
                and (header["options"]["numerical"] or row["version"] == 0), "incorrect directed forecast")
        tier = {"guaranteed_in_family": 3, "possible_only": 2, "unknown": 1, "unbound": 1, "disabled": 1,
                "impossible_in_family": 0}[status]
        tiers.append((disputed, tier))
        scores.append(probability(row["probability"]))
    def rank(key):
        return [i+1 for i in sorted(range(len(menu)), key=key, reverse=True)]
    require(header["order"] == rank(lambda i: (tiers[i], scores[i]))
            and header["raw"] == rank(lambda i: tiers[i])
            and header["no_goal"] == rank(lambda i: (tiers[i][0], scores[i]))
            and header["recommendation"] == (menu[header["order"][0]-1] if header["programs"] else None),
            "changed directed preference")


def verify_service(decision, contract, event, check):
    issued, paid = decision["reverse_experiment"], check["reverse_experiment"]
    order, header = issued["order"], issued["header"]
    probe = contract["reverse_probe"]
    require(issued["seal"] == digest(unsigned(issued)) and paid["event"] == event["event_id"]
            and probe["seal"] == order["seal"] == paid["seal"] == digest(header)
            and probe["question"] == order["question"] == paid["question"] == contract["question"]
            and probe["binding"] == paid["binding"] and probe["problem"] == paid["problem"]
            and paid["selected"] == probe["command"] == list(action(event["action"]))
            and order["served"] is paid["served"] is True and probe["before"] == event["before_ref"],
            "detached directed settlement")
    return ("pending", "directed_unknown") if paid["measured"] is None else ("resolved", "directed_measured")


def check_endpoint(header, order, paid, prior, after, comparable):
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    encoded = frame.ravel(order="F").tolist()
    shape = list(frame.shape)
    require(header["protection"]["image"] == digest([shape, encoded]) and
            paid["group"] == order["group"] == digest([shape, encoded, order["selected"]])
            and paid["comparable"] is comparable, "different image or comparison")
    if "target" not in header:
        require(paid["readings"] == 0 and paid["prediction"] is None and paid["measured"] is None and
                not paid["facts"] and not paid["traces"] and not paid["retry"], "unissued forecast")
        return
    rankings(header)
    target = header["target"]
    site = target["site"]
    require(type(site) is int and 1 <= site <= frame.size and
            paid["binding"] == target["binding"] == digest(["position", shape, site])
            and target["effect"] == digest(["write", target["token"]])
            and paid["problem"] == target["scope"] ==
            digest([1, header["anchor"], target["binding"], target["effect"]]), "wrong effect identity")
    reading = None
    if comparable:
        row, col = divmod(site - 1, shape[1])
        a, b = int(frame[row, col]), after["frame"][-1][row][col]
        reading = (0 if a == b else a*256+b) == target["token"]
    pred, = [r for r in header["predictions"] if r["cmd"] == order["selected"]]
    require(paid["measured"] is reading and paid["prediction"] is pred["prediction"]
            and paid["readings"] == int(bool(paid["facts"]))
            and (header["options"]["structural"] or not (paid["traces"] or paid["retry"])),
            "endpoint or intervention differs")


    pos = neg = 0
    denied = set()
    truth = {"proven": True, "disproven": False, "unknown_truth": None}
    for fact in paid["facts"]:
        c, side = truth[fact["condition"]], fact["side"]
        require(truth[fact["measured"]] is reading and fact["binding"] == target["binding"]
                and fact["effect"] == target["effect"] and side in ("sufficient", "necessary")
                and fact["event"] == paid["event"] and fact["group"] == paid["group"]
                and fact["id"] == digest([header["directions"], paid["event"], fact["binding"], fact["scope"]])
                and fact["proof"] == digest([header["directions"], fact["paths"]]), "wrong claim identity")
        trigger, expected = (reading, c) if side == "necessary" else (c, reading)
        outcome = ("incomparable" if not comparable else "missing_condition" if c is None else
                   "untriggered" if not trigger else "supported" if expected else "refuted")
        voted = bool(fact["paths"]) and c is (side == "sufficient")
        require(fact["outcome"] == outcome and voted is fact["voted"]
                and fact["eligible"] is (outcome in ("supported", "refuted")), "misclassified implication")
        if "independent_test" in fact:
            tested = fact["independent_test"]
            require(type(tested) is bool and fact["independent"] is (tested and voted)
                    and (not tested or (fact["eligible"] and any(not {paid["group"], paid["event"]}.intersection(p)
                                                                  for p in fact["paths"]))),
                    "unbacked direction test")
        if fact["independent"]:
            require(voted and fact["eligible"] and any(not {paid["group"], paid["event"]}.intersection(path)
                    for path in fact["paths"]), "self-confirmation")
        if voted:
            pos += side == "sufficient"
            neg += side == "necessary"
        if outcome == "refuted":
            denied.add(fact["scope"])
    require(pos == pred["pos"] and neg == pred["neg"] and set(paid["denied"]) == denied
            and all(z["scope"] in denied for z in paid["traces"]), "wrong denial or incomplete vote")
    if paid["score"]["status"] == "updated":
        p = probability(pred["probability"])
        require(header["options"]["numerical"] and comparable and
                all(math.isclose(a, b, abs_tol=1e-12)
                    for a, b in zip(paid["score"]["seed"], [int(reading)-p, p-int(reading)], strict=True))
                and paid["score"]["version"] == pred["version"] + 1, "wrong calibration")


def verify(settings, event, decision, check, prior, after, *, read):
    key = "reverse_experiment"
    required = settings is not None and read
    require((key in decision) == (key in check) == ("directed" in decision.get("step_review", {})) == required,
            "unsolicited or omitted directed experiment")
    if not required:
        return
    from tests.bench.v21_common_online import classify
    issued, paid = decision[key], check[key]
    header = issued["header"]
    cmd = list(action(event["action"]))
    require(configuration(settings) == configuration(header["options"])
            and header["before"] == event["before_ref"] and
            digest(unsigned(issued)) == issued["seal"] == decision["step_review"]["directed"]
            and event["event_id"] == paid["event"] and paid["selected"] == cmd, "changed prospect")
    if issued["status"] == "outside_menu":
        require(issued["selected"] == cmd and cmd not in header["menu"] and paid["served"] is False
                and paid["status"] == "outside_menu", "mislabelled late command")
        return
    order = issued["order"]
    require(issued["status"] == "frozen" and cmd == order["selected"] and cmd in header["menu"] and
            order["id"] == digest(unsigned(order, "id")) and
            order["seal"] == paid["seal"] == digest(header) and
            all(paid[k] == order[k] for k in ("served", "ranked", "changed", "without", "changed_question", "question")),
            "changed experiment commitment")
    submitted(header, order, decision["task_arbitration"])
    check_endpoint(header, order, paid, prior, after, classify(prior, event, after) == "continuous")

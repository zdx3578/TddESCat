"""Independently reopen frozen decisions, role payments and fresh target evidence."""
from collections import Counter
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import tomllib

import numpy as np

from scripts.v14_public_prefix import checked_payment_seal, ordered_event_paths, public_blob, read_public_file
from tests.bench.v22_transfer_audit import Target, continuous, digest, family, require, verify_contract


def command_of(action):
    return action["id"], action.get("x", -1), action.get("y", -1)


def signed(public, relative):
    data = read_public_file(public, relative)[0]
    return json.loads(data), sha256(data).hexdigest()


def dispatch(public, session, game, prior, prev, event, frame, *, target=True):
    cmd = command_of(event["action"])
    slot = event["command_ref"]
    filename = slot+".json"
    command = signed(public, Path("commands")/filename)[0]
    decision, commitment = signed(public, Path("decisions")/filename)
    require(command["command_id"] == decision["command_id"] == slot
            and command["event_id"] == event["event_id"] and command["kind"] == "action"
            and command["before_ref"] == decision["before_ref"] == event["before_ref"] == prev["event_id"]
            and command["expected_game_id"] == game and command["expected_guid"] == prior["guid"]
            and command["response_blob"] == event["response_blob"] and command["sequence"] == event["sequence"]
            and command["dispatch"] == event["dispatch"] and command["completion"] == "confirmed"
            and command["http_status"] == 200 and command_of(decision["action"]) == cmd,
            "crossed dispatch or unconfirmed outcome")
    require(event["dispatch"]["decision_sha256"] == commitment
            and event["dispatch"]["before_response"] == prev["response_blob"]
            and event["dispatch"]["before_frame_sha256"] == sha256(frame.tobytes(order="F")).hexdigest(),
            "unsealed decision or different prior image")
    request = command["request_body"]
    require(command["request_sha256"] == event["request_sha256"] == sha256(request.encode()).hexdigest(),
            "changed request bytes")
    body = json.loads(request)
    action, x, y = cmd
    require(action in prior["available_actions"] and body["guid"] == prior["guid"] and body["game_id"] == game
            and command["path"] == f"/api/cmd/ACTION{action}"
            and command_of(dict(body, id=action)) == cmd, "unsigned or illegal command")
    if action == 6:
        require(frame.shape == (64, 64) and 0 <= x < 64 and 0 <= y < 64
                and divmod(y*frame.shape[1]+x, frame.shape[1]) == (y, x), "invalid target click")
    else:
        require(x == y == -1, "unexpected parameters")
    ticket = decision.get("adjacent_effect")
    if ticket:
        if target:
            verify_contract(session, ticket)
    else:
        require(action == 7 or decision.get("isolated_probe") is not None, "missing transfer decision")
    return decision


def observed(before, outcome):
    ys, xs = np.nonzero(before != outcome)
    return {(int(x), int(y), int(before[y, x]), int(outcome[y, x])) for x, y in zip(xs, ys, strict=True)}


def interface_band(t, frame):
    """Conservative audit label only. A two-colour run between uniform flanks."""
    _, _, dx, dy = t["level"]["key"]
    if bool(dx) == bool(dy):
        return False
    lines = frame if dx else frame.T
    for index in {y if dx else x for x, y in t["members"]}:
        if not 0 < index < len(lines)-1:
            return False
        flank = lines[index-1, 0]
        if not np.all(lines[[index-1, index+1]] == flank) or flank in (t["u"], t["v"]):
            return False
        runs = [k for k, _ in groupby(lines[index])]
        if runs not in ([flank, t["u"], t["v"], flank], [flank, t["v"], t["u"], flank]):
            return False
    return True


def score(issued, before, outcome, valid, settled):
    counts = Counter()
    sides = {"game": Counter(), "level": Counter()}
    details = []
    counts.update(trials=len(issued["trials"]), groups=len(issued["items"]))
    continuation = set()
    for slot, t in enumerate(issued["trials"], 1):
        if t.get("kind") == "continuation":
            continuation.add(slot)
            code = t["level"]["status"]
            counts.update(continuation_questions=1, continuation_known=int(code == 10),
                          continuation_withdrawn=int(code == 9), continuation_control=0)
        for k, group in sides.items():
            if k == "game" and slot in continuation:
                continue
            r = t[k]
            group.update(queries=1, misbinding_rejected=int(r["wrong"] == 6),
                         empty_rejected=int(r["blank"] != 1), withheld=int(r["status"] == 9),
                         applicable=int(r["status"] == 1), conflicts=int(r["status"] == 3))
    probe = issued.get("probe")
    if probe is not None:
        counts.update(proposed=1, proposal_issued=int(probe["issued"]),
                      paid_exploration=int(probe["issued"] and probe["base"] and probe["index"] != 1))
    verdict = dict(status="boundary", program=issued["program"])
    if valid:
        hits = []
        new = set(map(tuple, issued["extra"]))
        truth = observed(before, outcome)
        counts.update(added=len(new), correct=len(truth & new), wrong=len(new-truth),
                      empty_false=int(bool(new) and not truth))
        contributions = {k: set() for k in sides}
        joined, other, bands = set(), set(), set()
        for item in issued["items"]:
            changes = set(map(tuple, item["changes"]))
            hit = changes <= truth
            hits.append(hit)
            providers = item["providers"]
            for k in providers:
                sides[k].update(used=1, exact=int(hit), failed=int(not hit), shared=int(len(providers) > 1))
                contributions[k].update(changes & new)
                if len(providers) == 1:
                    sides[k].update(exclusive=1)
            info = dict(slot=item["slot"], providers=providers, group_hit=hit, extra=len(changes & new))
            if item["slot"] in continuation:
                require(providers == ["level"], "directed prediction obtained a foreign provider")
                counts.update(continuation_used=1, continuation_exact=int(hit), continuation_failed=int(not hit))
                band = interface_band(issued["trials"][item["slot"]-1], before)
                info.update(kind="continuation", interface_band=band, control_credit=0)
                joined.update(changes & new)
                if band:
                    bands.update(changes & new)
            else:
                other.update(changes & new)
            details.append(info)
        # Repeated explanations of the same site are charged once. Removing one
        # supplier cannot remove a prediction also made by another supplier.
        for k, peer in (("game", "level"), ("level", "game")):
            if sides[k]["exclusive"]:
                delta = contributions[k] - contributions[peer]
                sides[k].update(added=len(delta), correct=len(delta & truth), wrong=len(delta-truth))
        if continuation:
            delta = joined-other
            band = bands & delta
            counts.update(continuation_added=len(delta), continuation_correct=len(delta & truth),
                          continuation_wrong=len(delta-truth), interface_band_added=len(band),
                          interface_band_correct=len(band & truth), interface_band_wrong=len(band-truth))
        counts.update(compared=len(hits), exact=sum(hits), failed=len(hits)-sum(hits))
        verdict.update(status="settled", hits=len(truth & new), added=len(new), confirmed=hits)
    else:
        counts.update(unknown=len(issued["items"]))
        for item in issued["items"]:
            if item["slot"] in continuation:
                counts["continuation_unknown"] += 1
            for k in item["providers"]:
                sides[k].update(unknown=1)
    if issued.get("arm") is not None:
        # A table miss (2) or an unavailable binding (7/8) is not evidence
        # of a cross-game role. Conflicts (3/4/5/9) still used a real row.
        matched = sum(not t.get("kind") and t["game"]["status"] in (1, 3, 4, 5, 9)
                      for t in issued["trials"])
        used = sides["game"]["used"]
        require(used <= matched and (not matched or issued["arm"] == "sealed"),
                "unmatched cross-game payment")
        counts.update(game_queries=matched, game_used=used)
    require(digest(settled) == digest(verdict), "wrong transfer payment")
    return counts, sides, details


def audit_target(public, game, packet_path, checksum, *, recorded_packet=None):
    raw = packet_path.read_bytes()
    source = json.loads(raw)
    require(sha256(raw).hexdigest() == checksum and source["target"] == family(game)
            and all(s["family"] != family(game) for s in source["sources"]), "leaked or changed target packet")
    config = tomllib.loads(read_public_file(public, "agent.toml")[0].decode())
    require(config["execution"]["v22_transfer_file"] == str(recorded_packet or packet_path)
            and config["execution"]["v22_transfer_sha256"] == checksum
            and "prior_evidence" not in config["learning"], "wrong transfer configuration")
    session = signed(public, "learning/session.json")[0]
    require(not session["frozen"] and session["transport_library"] ==
            dict(version=2, target=family(game), arm=source["arm"], library=checksum), "unsealed arm")
    if source["arm"] == "cold":
        require(not source["sources"] and not source["table"], "cold target has a prior")
    else:
        require(source["arm"] == "sealed" and source["sources"], "missing independent suppliers")
    book = Target(source, checksum)
    prior = prev = None
    rows = []
    by_domain = {"game": Counter(), "level": Counter()}
    total = Counter(game_queries=0, game_used=0)
    peak = 0
    at = 0
    seen = set()
    prefix = digest([game])
    for path in ordered_event_paths(public):
        event = signed(public, Path("events")/path.name)[0]
        eid, cmd = event["event_id"], command_of(event["action"])
        require(event["completion"] == "confirmed" and eid == path.stem and eid not in seen
                and (prev is None or prev["sequence"] < event["sequence"]), "event repeated or reordered")
        seen.add(eid)
        frozen = decision = None
        if cmd[0]:
            at += 1
            require(prior is not None, "target has no reset")
            image = np.asarray(prior["frame"][-1], np.uint8)
            decision = dispatch(public, session, game, prior, prev, event, image)
            ticket = decision.get("adjacent_effect")
            if ticket:
                owner = decision["task_arbitration"]["choice"]["source"]
                frozen = book.prepare(ticket, prev["event_id"], cmd, owner, image, prior["levels_completed"])
                overlay = ticket["generation"].get("operational") or {}
                other = overlay.get("without")
                if other:
                    original = dict(ticket, **{k: v for k, v in other.items() if k != "ordered"})
                    original["generation"] = dict(ticket["generation"], ordered=other["ordered"])
                    book.prepare(original, prev["event_id"], cmd, owner, image, prior["levels_completed"],
                                 alternate=True)
        # The response is first opened here, after checking the whole frozen assignment.
        response = json.loads(public_blob(public, event["response_blob"]))
        echo = response["action_input"]
        require(response["game_id"] == game and cmd == command_of(dict(echo["data"], id=echo["id"])),
                "wrong game or command echo")
        after = np.asarray(response["frame"][-1], np.uint8)
        valid = continuous(prior, response, cmd)
        visible = [response[k] for k in ("state", "levels_completed", "win_levels", "full_reset",
                                          "available_actions", "frame")]
        following = digest([prefix, cmd, visible])
        detail = dict(step=at, event=eid, command=cmd, prefix=prefix, after=following,
                      level=response["levels_completed"], valid=valid, groups=[])
        if cmd[0]:
            total.update(actions=1, continuous=int(valid), isolated=int(frozen is None))
            detail.update(decision=event["dispatch"]["decision_sha256"],
                          response=event["response_blob"], predecessor=event["before_ref"])
            if valid and ticket:
                edits = {tuple(e[1:]) for e in ticket["forecast"]["edits"] if not e[0]}
                truth = observed(image, after)
                detail.update(predicted=sorted(edits), correct=sorted(edits & truth), changed=len(truth))
            check, paid = signed(public, Path("checks")/(event["command_ref"]+".json"))
            checked_payment_seal(public, session, decision, event, event["dispatch"]["decision_sha256"], paid)
            if frozen:
                counts, sides, groups = score(frozen, image, after, valid, check["adjacent_effect"]["transport"])
                total.update(counts)
                for k in sides:
                    by_domain[k].update(sides[k])
                detail.update(counts=counts, providers=sides, groups=groups, reasons=frozen["reasons"],
                              keys=[dict(game=t["game"]["status"], level=t["level"]["status"],
                                         witness=t["witness"], local=t["game"]["blockers"] + t["level"]["blockers"],
                                         **({"kind": t["kind"]} if "kind" in t else {"game_key": t["game"]["key"]}))
                                    for t in frozen["trials"]])
        else:
            total.update(resets=1)
        if valid:
            book.observe(image, after, prev["event_id"], eid, cmd, prior["levels_completed"])
        else:
            book.boundary()
        peak = max(peak, response["levels_completed"])
        rows.append(detail)
        prior, prev, prefix = response, event, following
    require(total["actions"] and rows[0]["command"][0] == 0, "no target usage")
    return dict(game=game, arm=source["arm"], library=checksum, peak=peak, terminal=prior["state"],
                counts=total, providers=by_domain, rows=rows)

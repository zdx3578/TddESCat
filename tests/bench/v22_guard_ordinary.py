"""Read individual V22 public dispatches against five already sealed review files."""

from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import checked_payment_seal, ordered_event_paths, public_blob, read_public_file
from scripts.v22_operational import digest, require
from scripts.v22_receipts import observation, receipt_evidence
from tests.bench.v21_common_online import binding, classify
from tests.bench.v22_generated_reads import checksum


def ordinary(row, directory, observer, write):
    game = row["game"]
    public = directory/row["batch"]/"captures"/game/game/"public"
    receipts = directory/row["review"]/"receipts"
    source = receipts/"summary.json"
    require(checksum(source) == row["summary"], "different ordinary review")
    original = json.loads(source.read_bytes())
    require(original["game"] == game and original["receipt_evidence"] == receipt_evidence(receipts) and
            not original.get("partial"), "unbound public receipt set")
    steps = json.loads((receipts/"steps.json").read_bytes())
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    commitments = sha256()
    links = set()
    prior = previous = prefix = None
    for path in ordered_event_paths(public):
        event = json.loads(read_public_file(public, path.relative_to(public))[0])
        ref = event["event_id"]
        command = list(binding(event["action"]))
        require(path.stem == ref and ref not in links and event["completion"] == "confirmed",
                "bad public occurrence")
        links.add(ref)
        if not command[0]:
            observer.reset()
            prior = json.loads(public_blob(public, event["response_blob"]))
            previous = ref
            if prefix is None:
                prefix = digest([prior["game_id"]])
            prefix = digest([prefix, command, observation(prior)])
            continue
        name = event["command_ref"]+".json"
        encoded, _ = read_public_file(public, Path("decisions")/name)
        seal = sha256(encoded).hexdigest()
        require(seal == event["dispatch"]["decision_sha256"] and previous == event["before_ref"],
                "changed dispatch or skipped response")
        commitments.update(bytes.fromhex(seal))
        decision = json.loads(encoded)
        domain = decision.get("operational_domain") or {}
        revoked = set()
        if "events" in domain and not domain.get("stamp", {}).get("locked"):
            revoked = {s.event for s in observer.samples}-set(domain["events"])
        observer.prepare(previous, prior, command, decision.get("generated_reads"),
                         revoked=revoked, isolated="isolated_probe" in decision)
        # The public response and its verdict are opened only after the full
        # pre-dispatch request, erasures and object returns were established.
        visible = json.loads(public_blob(public, event["response_blob"]))
        header = visible["action_input"]
        require([header["id"], header["data"].get("x", -1), header["data"].get("y", -1)] == command,
                "different public command")
        raw, _ = read_public_file(public, Path("checks")/name)
        checked_payment_seal(public, session, decision, event, seal, sha256(raw).hexdigest())
        paid = json.loads(raw).get("generated_reads")
        boundary = classify(prior, event, visible)
        if boundary == "continuous" and not decision.get("adjacent_effect"):
            boundary = "isolated_probe"
        result = observer.settle(ref, visible, paid, boundary)
        step = steps[result["step"]-1]
        require(step["action"] == command and step["prefix"] == prefix and step["event"] == ref and
                step["decision"] == seal and step["boundary"] == boundary and step["before"] == previous and
                (step.get("generated_reads") or {}).get("seal") == result.get("seal"),
                "misaligned original payment")
        prefix = digest([prefix, command, observation(visible)])
        write(result)
        previous, prior = ref, visible
    require(len(steps) == len(observer.seen) == original["actions"] and
            len(links)-len(steps) == original["resets"] and prefix == original["last_prefix"] and
            commitments.hexdigest() == original["commitments"] and checksum(source) == row["summary"] and
            original["receipt_evidence"] == receipt_evidence(receipts), "incomplete or altered public review")
    return dict(case="ordinary", game=game.split("-")[0], source=row["summary"], schedule=row["summary"],
                issued=original["receipt_evidence"], commitments=original["commitments"])

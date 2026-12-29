"""Extract only publicly issued observations after validating protocol-56 seals."""
import gzip
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import (checked_payment_index, checked_payment_seal, ordered_event_paths,
                                      public_blob, read_public_file)
from scripts.v21_capture_identity import file_digest
from scripts.v22_forks import timeline
from scripts.v22_operational import digest, require
from scripts.v22_receipts import observation
from tests.bench.v22_ordered_blind import independence


MANIFEST = "7fe20b3e27f07ea29875a369effe699c2b974f01c8711fece9f8500e1d06ebac"
STATUS = "d3672617a78e053c67c497598c0f615b86638f64118422332fc8b28b8e1988b7"
SOURCE = "1e36229b0a447b1859394d5f2db6d6015b364f4d"


def identity(root):
    require(file_digest(root/"manifest.json") == MANIFEST and file_digest(root/"status.json") == STATUS,
            "different archived source")
    manifest = json.loads((root/"manifest.json").read_bytes())
    require(manifest["verifier"]["commit"] == SOURCE and not manifest["verifier"]["dirty"] and
            manifest["config"]["solver_protocol"] == 56 and len(set(manifest["games"])) == 25 and
            len(manifest["games"]) == 25, "wrong blinded cohort")
    return sorted(manifest["games"])


def collect(root, game):
    public = root/"captures"/game/game/"public"
    receipts = root/"checks"/game/"receipts"
    pins = {p: file_digest(p) for p in (public/"learning/session.json", receipts/"steps.json",
                                      receipts/"resets.json", receipts/"summary.json")}
    session, steps, resets, summary = [json.loads(p.read_bytes()) for p in pins]
    require(session["common_action_version"] == summary["protocol"] == 56 and not session["frozen"]
            and session["paid_check_version"] == 1 and summary["game"] == game and
            len(steps) == summary["actions"] and len(resets) == summary["resets"], "missing historical payments")
    history = timeline(public, game)
    commands, groups, records = [], set(), []
    last = prior = sequence = None
    prefix = digest([game])
    step = reset = 0
    for path, entry in zip(ordered_event_paths(public), history, strict=True):
        raw = read_public_file(public, "events/"+path.name)[0]
        event = json.loads(raw)
        seq, key = event["sequence"], event["event_id"]
        require((sequence is None or seq == sequence+1) and key == path.stem == entry["event"] and
                entry["prefix"] == prefix and event["command_ref"] == entry["command"], "crossed command ledger")
        cmd = list(entry["action"])
        data = json.loads(public_blob(public, event["response_blob"]))
        require(observation(data) == entry["response"], "changed replay response")
        proof = dict(event=sha256(raw).hexdigest(), blob=event["response_blob"])
        group = None
        if cmd[0]:
            item = steps[step]
            step += 1
            name = entry["command"]+".json"
            decision_raw = read_public_file(public, "decisions/"+name)[0]
            check_raw = read_public_file(public, "checks/"+name)[0]
            decision, check = json.loads(decision_raw), json.loads(check_raw)
            seal = sha256(decision_raw).hexdigest()
            payment = sha256(check_raw).hexdigest()
            require(item["step"] == step and item["event"] == key and item["action"] == cmd
                    and item["before"] == last == event["before_ref"] == decision["before_ref"] and
                    item["prefix"] == prefix and item["command"] == entry["command"] and
                    decision["action"] == event["action"] and seal == item["decision"] == entry["decision"],
                    "changed dispatch, step or prefix")
            checked_payment_seal(public, session, decision, event, seal, payment)
            group = independence(event, decision, check, prior, data)
            require(group is None or group == key or group in groups, "unbound historical origin")
            if group:
                groups.add(group)
            proof.update(dispatch=seal, paid=payment)
            commands.append(entry["command"])
        else:
            item = resets[reset]
            reset += 1
            require(item["event"] == key and item["step"] == step and item["prefix"] == prefix, "changed reset")
        records.append(dict(event=key, sequence=seq, command=cmd, response=entry["response"], group=group,
                            proof=proof))
        prefix = digest([prefix, cmd, entry["response"]])
        sequence, last, prior = seq, key, data
    checked_payment_index(public, session, commands)
    require(step == len(steps) and reset == len(resets) and prefix == summary["last_prefix"] and
            all(file_digest(p) == expected for p, expected in pins.items()), "omitted or changed payments")
    return dict(game=game, prefix=prefix, steps=step, resets=reset, independent_groups=len(groups),
                records=records, archived={p.name: h for p, h in pins.items()})


def extract(root, output):
    games = identity(root)
    output.mkdir(exist_ok=False)
    result = dict(scope="original_protocol56_prefix", manifest=MANIFEST, status=STATUS, source=SOURCE,
                  authority=False, games=games, included={}, unverified={})
    for game in games:
        try:
            row = collect(root, game)
        except (KeyError, ValueError, IndexError, OSError) as error:
            result["unverified"][game] = str(error)
            print(game, str(error), flush=True)
            continue
        path = output/(game+".json.gz")
        with gzip.open(path, "xt", compresslevel=2) as stream:
            json.dump(row.pop("records"), stream, separators=(",", ":"))
        result["included"][game] = dict(row, records=file_digest(path))
        print(game, row["steps"], row["independent_groups"], flush=True)
    require(identity(root) == games, "different material at end of export")
    (output/"summary.json").write_text(json.dumps(result, sort_keys=True, indent=2)+"\n")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    extract(options.root, options.output)

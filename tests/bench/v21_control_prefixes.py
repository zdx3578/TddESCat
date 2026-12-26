"""Extract only confirmed public decisions and receipts for fixed, numbered prefixes."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys


def load_json(file, digest=None):
    body = file.read_bytes()
    if digest and sha256(body).hexdigest() != digest:
        raise ValueError(f"Checksum failure: {file}")
    return json.loads(body)


def cases(public, starts):
    if not starts or not all(origin > 0 and 0 < seen <= length for origin, length, seen in starts):
        raise ValueError("Invalid plan or prefix length")
    requested = {i + offset: (i, length, offset + 1) for i, length, seen in starts for offset in range(seen)}
    if len(requested) != sum(seen for _, _, seen in starts):
        raise ValueError("Overlapping control prefixes")
    number, active = 0, None
    previous = None
    for file in sorted((public / "events").glob("*.json")):
        event = load_json(file)
        if event["completion"] != "confirmed":
            raise ValueError("Unconfirmed public receipt")
        # The paid clock counts isolated action 7 too. Only RESET leaves it unchanged.
        if event["action"]["id"]:
            number += 1
            if number in requested:
                origin, length, step = requested.pop(number)
                proof = event["dispatch"]
                decision = load_json(public / "decisions" / (event["command_ref"] + ".json"), proof["decision_sha256"])
                ctrl = decision["adjacent_effect"]["control"]
                check = load_json(public / "checks" / (event["command_ref"] + ".json"))
                settled = check["adjacent_effect"]["control"]
                if not (ctrl.get("adopted") and ctrl.get("step") == step and ctrl["current"]["length"] == length
                        and ctrl["before"] == previous["event_id"] == event["before_ref"]
                        and previous["response_blob"] == proof["before_response"]
                        and settled["event"] == event["event_id"] and settled["id"] == ctrl["id"]):
                    raise ValueError(f"Different decision at {public.parent.name} paid {number} {event['command_ref']}")
                if step == 1:
                    active = ctrl["id"]
                if active != ctrl["id"]:
                    raise ValueError("Changed control plan")

                def receipt(key):
                    if not isinstance(key, str) or len(key) != 64 or not all(c in "0123456789abcdef" for c in key):
                        raise ValueError("Bad public envelope")
                    return load_json(public / "blobs" / key, key)

                frozen = {k: ctrl[k] for k in ("id", "current", "plan", "step", "issued", "before")}
                if ctrl.get("debate"):
                    frozen["debate"] = ctrl["debate"]
                    frozen["backend"] = {"result": {"selected": ctrl["backend"]["result"]["selected"]}}
                yield dict(game=public.parent.name, number=number, origin=origin, event=event,
                           before=receipt(proof["before_response"]), after=receipt(event["response_blob"]),
                           ctrl=frozen, result=settled)
                del decision, check
                if not requested:
                    break
        previous = event
    if requested:
        raise ValueError("Missing prefix")


def extract(root, manifest, stream):
    if load_json(root / "collection-start.json")["commit"] != manifest["build"]:
        raise ValueError("Wrong collection identity")
    with gzip.GzipFile(fileobj=stream, mode="wb", compresslevel=3, mtime=0) as out:
        for game, starts in sorted(manifest["plans"].items()):
            public, = root.glob(game + "-*/*/public")
            for row in cases(public, starts):
                row["build"] = manifest["build"]
                out.write((json.dumps(row, separators=(",", ":")) + "\n").encode())
            print(game, len(starts), file=sys.stderr, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection", type=Path)
    parser.add_argument("selection", type=Path)
    args = parser.parse_args()
    extract(args.collection, load_json(args.selection), sys.stdout.buffer)

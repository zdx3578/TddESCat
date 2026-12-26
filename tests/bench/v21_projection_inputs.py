"""Project only the columns consumed by the three finite-action replay checks."""
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys


def sealed(path, digest):
    body = path.read_bytes()
    if sha256(body).hexdigest() != digest:
        raise ValueError(f"Wrong source digest at {path}")
    return json.loads(body), len(body)


def transition_tables(arb):
    domains = {}
    requests = []
    for p in arb["candidates"]:
        if p["source"] != "endpoint" or p["reason"] != "test_endpoint_transform":
            continue
        _, key, ids, _, body = p["subject"]
        key = tuple(key)
        if not isinstance(ids, list) or ids != domains.setdefault(key, ids) or ids != sorted(set(ids)):
            raise ValueError("Different transition tables on the sampled command")
        if body and "endpoint_variable" in body:
            models = body["models"]
            requests.append([key, body["endpoint_variable"][0] == "reading",
                             [m["definition"] for m in models], [m["version"] for m in models]])
        else:
            requests.append([key, None, [], []])
    return dict(domains=list(domains.items()), questions=requests)


def service_inputs(arb):
    fields = ("source", "question", "action", "control", "reason", "information", "unit", "separation",
              "planning_service", "receipt_goal", "goal_continuation", "visual_continuation", "root_consequence")
    offers = []
    for p in arb["candidates"]:
        if p["ready"]:
            v = {k: p[k] for k in fields if k in p}
            if "root_consequence" in v:
                v["subject"] = [p["subject"][0]]
            offers.append(v)
    refs = {p["root_consequence"]["domain"]["projection"] for p in offers if "root_consequence" in p}
    return dict(offers=offers, proofs={k: arb["planning_proofs"][k] for k in sorted(refs)},
                ready=arb["ranking_ready"], branches=arb["branch_continuations"],
                history=arb["history_continuations"], joint=arb["revision_service_version"] in (3, 4),
                remaining=arb["remaining_actions"], before_ref=arb["comparison_before"],
                expected=arb["comparison"]["opportunities"])


def project(root, game, num, purpose):
    public, = root.glob(game + "-*/*/public")
    events = sorted((public / "events").glob("*.json"))
    ref = f"c{num:09d}"
    end = next(i for i, x in enumerate(events) if x.stem.endswith(ref))
    event = json.loads(events[end].read_bytes())
    if event["command_ref"] != ref or event["completion"] != "confirmed":
        raise ValueError("Unconfirmed public action")
    digest = event["dispatch"]["decision_sha256"]
    raw, size = sealed(public / "decisions" / (ref + ".json"), digest)
    arb = raw["task_arbitration"]
    meta = dict(game=game, number=num, digest=digest, size=size)
    if purpose == "carriers":
        return dict(meta, **transition_tables(arb))
    if purpose == "service":
        return dict(meta, **service_inputs(arb))
    if purpose != "revisits":
        raise ValueError("Unknown projection")
    prefix = []
    for path in events[:end]:
        prior = json.loads(path.read_bytes())
        key = prior["response_blob"]
        response, _ = sealed(public / "blobs" / key, key)
        prefix.append([prior, response])
    return dict(meta, prefix=prefix, dispatch=event, arbitration=arb)


def extract(root, manifest, data):
    if json.loads((root / "collection-start.json").read_bytes())["commit"] != manifest["build"]:
        raise ValueError("Different collection")
    with gzip.GzipFile(fileobj=data, mode="wb", compresslevel=3, mtime=0) as out:
        for purpose, selection in manifest["samples"].items():
            for game, number in selection:
                record = project(root, game, number, purpose)
                out.write((json.dumps(record, separators=(",", ":")) + "\n").encode())
                print(purpose, game, number, file=sys.stderr, flush=True)
                del record


if __name__ == "__main__":
    extract(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_bytes()), sys.stdout.buffer)

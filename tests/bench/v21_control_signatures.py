"""Check the unsigned public inputs, sealed output, and every pre-action target reading."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import csv
import gzip
import json

from tests.bench.v21_control_protocol import canonical, digest, documents, require


def raw_digest(path):
    check = sha256()
    with gzip.open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            check.update(block)
    return check.hexdigest()


def issuance(joint, signed, archive):
    source = signed.parent / "issued.json"
    report = json.loads(source.read_bytes())
    live = joint / "live"
    expected = ["identity.json", *(game + ".jsonl.gz" for game in archive["games"])]
    require(report["history"] == {name: digest(live / name) for name in expected}, "wrong signer history")
    require(report["order"] in ("direct", "reverse") and report["seal"] == raw_digest(signed),
            "changed uncompressed predictions")
    require(report["results"]["signed.jsonl.gz"] == digest(signed), "changed compressed predictions")
    files = ("native.txt", "conflicts.tsv", "programs.tsv", "frozen.tsv")
    for name in files:
        require(digest(signed.parent / name) == report["results"][name], "changed signer artifact")
    require(set(report["games"]) == set(archive["games"]) and report["source"], "incomplete issuer manifest")
    with (signed.parent / "frozen.tsv").open() as stream:
        for row, prediction in zip(documents(signed), csv.DictReader(stream, delimiter="\t"), strict=True):
            command = [int(prediction[k]) for k in ("action", "column", "row")]
            require(row["action"] == command and row["capture"] == prediction["capture"]
                    and row["step"] == int(prediction["step"]), "unbound frozen action")
            if row["target"]:
                versions = [r["generated"] for r in row["forecasts"] if r["command"] == command]
                require(versions == [prediction["generated"]], "different prediction on the original command")
    return dict(manifest=digest(source), order=report["order"], source=report["source"], totals=report["totals"],
                seal=report["seal"], results=report["results"], games=report["games"])


def reversed_order(joint, signed, archive, direct, reverse):
    other = issuance(joint, reverse, archive)
    require((direct["order"], other["order"]) == ("direct", "reverse"), "wrong signer order")
    builds = [sorted((Path(path).name, value) for path, value in r["source"].items()) for r in (direct, other)]
    require(builds[0] == builds[1], "different issuer code in order check")
    if direct["seal"] != other["seal"]:
        for a, b in zip(documents(signed), documents(reverse), strict=True):
            if a != b:
                keys = sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k))
                raise ValueError(f"candidate order changed {a['capture']}/{a['step']} {keys}")
        raise ValueError("candidate order changed raw serialization")
    require(direct["games"] == other["games"] and direct["totals"] == other["totals"], "order changed workload")
    return other


def validate_scores(item, signed, row):
    """Independently answer the same position questions. Do not change the proposed choice."""
    totals = Counter(dispatch=1, isolated=int(item.action[0] == 7), opportunities=int(bool(item.target)),
                     switched=int(bool(item.target) and signed.selected != item.action),
                     candidates=len(signed.forecasts), projected=0, matches=0)
    if not item.target:
        return totals
    answers = {c: forecast.answer(item.target) for c, forecast in signed.forecasts.items()}
    rival = answers[item.baseline]
    results = {}
    for command in item.commands:
        current = answers[command]
        hit = current.count(True)
        opposed = current.count(False)
        distinct = sum(a is True and b is False for a, b in zip(current, rival, strict=True))
        shared = sum(a is True and b is True for a, b in zip(current, rival, strict=True))
        status = ("comparison" if command == item.baseline else "covered" if hit == len(item.target)
                  else "opposed" if opposed else "unknown")
        results[command] = dict(hit=hit, contradicted=opposed, unknown=current.count(None),
                                distinct=distinct, shared=shared, status=status)
        totals.update(projected=hit + opposed, matches=hit)
    require(canonical(row["scores"]) == canonical(list(results.values())), "incorrect target scores")
    require(row["compared"] == totals["projected"] and row["matches"] == totals["matches"],
            "incorrect equalizer counts")
    if signed.selected is not None and not signed.changed_target:
        active = results[signed.selected]
        strict = ("refuted" if active["status"] == "opposed" or any(v is True for v in rival) else
                  "supported" if active["distinct"] == len(item.target) else "unknown")
        require(row["strict"] == strict, "incorrect strict claim")
    return totals

"""Independently replay the Julia typed-construction regression packet and reject changed evidence."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.v14_public_validation import read_open_effect_value, semantic_digest
from tests.bench.v14_numeric_process import verified_typed_source


def replay(packet):
    value=read_open_effect_value(packet["expression"],packet["operand"],packet["before"],{})
    if value!=packet["expected"]:
        raise ValueError("Source-external prediction differs")
    with TemporaryDirectory() as tmp:
        public=Path(tmp)
        (public/"events").mkdir()
        (public/"blobs").mkdir()
        for row in packet["packets"]:
            raw=json.dumps(row["response"]).encode()
            ref=sha256(raw).hexdigest()
            (public/"blobs"/ref).write_bytes(raw)
            event={**row["event"],"response_blob":ref}
            (public/"events"/(event["event_id"]+".json")).write_text(json.dumps(event))
        row=packet["evidence"]
        proof=row["typed_evidence"]
        verified_typed_source(public,proof,row["events"],row["stable_id"])
        for field in ("rows","phase","read"):
            wrong=deepcopy(proof)
            window=wrong["samples"][0]["observed_windows"][0]
            if field=="rows":
                window[field].pop()
            elif field=="phase":
                window[field]+=1
            else:
                window[field]="false-range"
            wrong["evidence_ref"]=semantic_digest(wrong["samples"])
            try:
                verified_typed_source(public,wrong,row["events"],row["stable_id"])
            except ValueError:
                continue
            raise ValueError("Accepted a changed source "+field)
    return {"heldout":value,"source_events":len(proof["samples"]),"corruptions_rejected":3}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("packet",type=Path)
    print(json.dumps(replay(json.loads(parser.parse_args().packet.read_bytes()))))

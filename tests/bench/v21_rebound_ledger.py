"""Reduce a frozen Julia ticket stream to the public inputs read by historical rebinding."""
import argparse
import gzip
import json
from pathlib import Path

from scripts.v21_dimension_program import encode
from tests.bench.v21_rebound_sources import output
from tests.bench.v21_unseen_protocol import digest


def reduce_tickets(source, destination):
    count = 0
    with gzip.open(source) as stream, output(destination) as sink:
        for line in stream:
            row = json.loads(line)
            fields = {k: row[k] for k in ("game", "number", "command", "screen")}
            forecast = row["ticket"]["forecast"]
            edits = [e for e in forecast["edits"] if e[0] == 0]
            fields["ticket"] = dict(forecast=dict(edits=edits, expects_empty=forecast["expects_empty"]))
            sink.write((encode(fields)+"\n").encode())
            count += 1
    return dict(source=digest(source), reduced=digest(destination), count=count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print(encode(reduce_tickets(args.source, args.destination)))

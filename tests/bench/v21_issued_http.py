"""Replay sealed plans against the official local HTTP server, retaining the actual public replies."""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import requests

from tddesc_tools.resource_watch import watch_resources
from tests.bench.v21_inverse_review import digest, encode, require, save
from tests.bench.v21_inverse_review_audit import prefix_history, read

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT/"python/src/tddesc_env/serve.py"
CONFIG = ROOT/"config/bench_server.toml"


@contextmanager
def official(bundle, dest):
    work = dest/"server"
    command = [sys.executable, "-B", SERVER, "--config", CONFIG,
               "--games", bundle/"environment_files", "--work", work]
    with (dest/"server.log").open("xb") as log:
        process = subprocess.Popen(command, stdout=log, stderr=log)
        try:
            limit = time.monotonic()+60
            ready = work/"ready.json"
            while not ready.is_file():
                require(process.poll() is None and time.monotonic() < limit, "HTTP server did not start")
                time.sleep(.05)
            yield "http://127.0.0.1:"+str(read(ready)["port"])
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=30)


def normalize(data, command, game):
    action = data["action_input"]
    require(data["game_id"] == game and action["data"].get("game_id", game) == game
            and action["id"] == command[0] and not set(action["data"])-{"x", "y", "game_id"}
            and [action["data"].get(k, -1) for k in ("x", "y")] == command[1:], "wrong command echo")
    header = {k: data[k] for k in ("state", "levels_completed", "win_levels", "full_reset", "available_actions")}
    header["action_input"] = dict(id=command[0], data={k: action["data"][k] for k in ("x", "y") if k in action["data"]})
    return header, data["frame"]


def execute(out, bundle):
    dest = out/"sdk"
    identity, seal = read(out/"identity.json"), read(out/"seal.json")
    game = identity["game"]
    capture = out/(game+".jsonl.gz")
    ticket = out/"plans.json.gz"
    config = json.loads(gzip.decompress(ticket.read_bytes()))
    require(digest(ticket) == seal["seal"] and config["capture"] == digest(capture)
            and config["forecast"] == digest(out/"committed.json") and digest(out/"identity.json") == seal["identity"]
            and digest(Path(__file__)) == seal["sdk"], "unsealed dispatch")
    require(identity["catalog_sha256"] == digest(bundle/"offline_public_games_manifest.json")
            and all(version(k) == v for k, v in identity["sdk"].items()), "wrong installed versions")
    stage = read(out/"committed.json")["stages"]["issued"]
    prefix = prefix_history(capture, stage["before"])
    summary = dict(game=game, seal=seal["seal"], sdk=identity["sdk"], catalog=identity["catalog_sha256"],
                   server=digest(SERVER), config=digest(CONFIG), program=seal["sdk"], mode="official_offline_http")
    save(dest/"start.json", summary)
    start = time.monotonic_ns()
    ledger, raw = dest/"sdk.jsonl.gz", dest/"http.jsonl.gz"
    totals, samples = Counter(), {}
    costs = dict(arrivals=totals, held={})
    with official(bundle, dest) as url, requests.Session() as session, gzip.open(raw, "xb") as wire, gzip.open(ledger, "xb") as log:
        session.trust_env = False

        def record(kind, **payload):
            log.write(encode(dict(kind=kind, time_ns=time.time_ns(), **payload))+b"\n")

        def post(route, body):
            response = session.post(url+route, json=body, timeout=(15, 60), allow_redirects=False)
            result = response.json()
            wire.write(encode(dict(path=route, request=body, status=response.status_code,
                                   digest=sha256(response.content).hexdigest(), data=result))+b"\n")
            require(response.status_code == 200, "unsuccessful public response")
            return result

        record("seal", **summary)
        for i, trial in enumerate(config["plans"]["arrivals"]):
            require(digest(ticket) == seal["seal"], "changed plan")
            key = dict(batch="arrivals", trial=i)
            record("open", **key, anchor=stage["before"])
            totals["sessions"] += 1
            card = post("/api/scorecard/open", {})["card_id"]
            guid = header = None
            try:
                for side, commands in (("prefix", [p[0] for p in prefix]),
                                       ("test", [f["command"] for f in trial["forecasts"]])):
                    for step, command in enumerate(commands, int(side == "test")):
                        n, x, y = command
                        tick = dict(**key, side=side, step=step)
                        if guid is None:
                            require(command == [0, -1, -1] and step == 0, "missing initial reset")
                            body = dict(game_id=game, card_id=card)
                            totals["resets"] += 1
                        else:
                            require(header["state"] == "NOT_FINISHED" and n in header["available_actions"]
                                    and 1 <= n <= 6, "ineligible or isolated action")
                            if side == "test":
                                require(sorted(header["available_actions"]) == sorted(stage["menu"])
                                        and header["levels_completed"] == prefix[-1][1]["levels_completed"],
                                        "plan crossed its applicability boundary")
                            body = dict(game_id=game, guid=guid)
                            if n == 6:
                                body.update(x=x, y=y)
                            totals[side+"_actions"] += 1
                        record("dispatch", **tick, command=command)
                        data = post("/api/cmd/"+("RESET" if not n else f"ACTION{n}"), body)
                        require(data["guid"] and guid in (None, data["guid"]), "session changed")
                        guid = data["guid"]
                        header, frames = normalize(data, command, game)
                        sample = sha256(encode([header, frames])).digest()
                        if sample not in samples:
                            samples[sample] = len(samples)
                            record("sample", sample=samples[sample], header=header, frames=frames)
                        record("receipt", **tick, sample=samples[sample])
                        if side == "prefix":
                            require((command, header, frames) == prefix[step], f"different prefix at {i}/{step}")
                            totals["verified_prefix_receipts"] += 1
                record("close", **key, issued=len(trial["forecasts"]), after=header["levels_completed"])
            finally:
                post("/api/scorecard/close", dict(card_id=card))
                log.flush()
                wire.flush()
        record("finish", counts=costs, samples=len(samples))
    save(dest/"finish.json", dict(summary, counts=costs, samples=len(samples), ledger=digest(ledger),
                                  wire=digest(raw), elapsed_ns=time.monotonic_ns()-start))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    folder = args.output/"sdk"
    folder.mkdir()
    with watch_resources(folder, os.getpid(), "issued-http"):
        execute(args.output, args.bundle)

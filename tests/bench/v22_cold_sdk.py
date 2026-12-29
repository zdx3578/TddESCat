"""A source is sealed before four new SDK openings. This code cannot select a game by its answers."""
from collections import Counter
import gzip
from importlib.metadata import version
import json
from pathlib import Path

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import plan as roster
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import PINS, grid_to_screen, verify_bundle
from tests.bench.v21_unseen_protocol import Issue, validate_reply
from tests.bench.v21_unseen_stream import PublicSDK, append
from tests.bench.v22_cold_method import Experiment, summarize
from tests.bench.v22_ordered_panel import Trial, data, encode, native
from tests.bench.v22_ordered_query import bind, origin
from tests.bench.v22_transfer_source_rule import CHOSEN, reconstitute, schedule, select
from tests.bench.v22_unpaid_questions import ARCHIVE, PANEL, PILOT
from tests.bench.v22_visible_map_effects import old_contexts


REGISTERED = "c8eb2537397247a12809ae8c0ec130d7fc7a6aef"
BUDGET = 50


class Exchange:
    """A new wire is exclusive. In review the interface cannot use a client."""
    def __init__(self, path, sdk, game):
        self.api, self.game = sdk, game
        self.stream = gzip.open(path, "xb", compresslevel=2) if sdk is not None else gzip.open(path, "rb")
        self.prior = self.pending = None
        self.index = self.clock = 0

    def __enter__(self):
        return self

    def event(self, kind, number, value=None):
        if self.api is not None:
            append(self.stream, kind, number, value, durable=True)
            return value
        raw = next(self.stream, None)
        require(raw, "missing raw event")
        row = json.loads(raw)
        require(set(row) == {"kind", "number", "value", "time_ns"} and row["kind"] == kind
                and row["number"] == number and self.clock < row["time_ns"], "different or late event")
        self.clock = row["time_ns"]
        require(value is None or encode(row["value"]) == encode(value), "changed prospective record")
        return row["value"]

    def step(self, step, command, identity):
        cmd = tuple(command)
        require(step == self.index and self.pending is None and
                (cmd == (0, -1, -1) if not step else grid_to_screen(cmd, self.prior) == cmd),
                "ineligible or repeated issuance")
        self.event("dispatch", step, dict(command=command, packet=identity))
        issue = Issue(step, cmd, {})
        self.pending = step
        value = self.api.call(self.game, issue) if self.api is not None else None
        raw = self.event("receipt", step, value)
        self.prior = validate_reply(raw, issue, self.prior)
        return raw

    def close_step(self, step, content):
        require(self.pending == step, "unissued or repeated settlement")
        self.event("settlement", step, content)
        self.index += 1
        self.pending = None

    def __exit__(self, error, *_):
        try:
            if not error:
                require(self.pending is None and (self.api is not None or not self.stream.read(1)), "extra or missing event")
        finally:
            self.stream.close()


def sources():
    # Bind both the native and independent readers. The phase protocol of
    # this sealed producer is determined by code, never by an input field.
    files = [ROOT/"scripts"/"v22_revision_clients.jl", ROOT/"scripts"/"v22_generated_reads.py",
             ROOT/"scripts"/"v22_generated_methods.py", ROOT/"scripts"/"v22_revision_study.py",
             ROOT/"scripts"/"v22_revision_gaps.py", ROOT/"scripts"/"v22_ordered_revisions.py",
             ROOT/"julia"/"TddESCat"/"src"/"GeneratedReads.jl"]
    files.extend(Path(__file__).with_name(n) for n in (
        "v22_transfer_source_rule.py", "v22_transfer_source_rule.jl", "v22_ordered_blind.jl",
        "v22_ordered_panel.py", "v22_cold_method.py", "v22_cold_sdk.py", "v21_unseen_stream.py"))
    return {str(f.relative_to(ROOT)): file_digest(f) for f in files}


def contexts(source, pilot, game):
    with gzip.open(source/(game+".json.gz")) as stream:
        records = json.load(stream)
    known = old_contexts(game) | set(pilot["games"].get(game, {}).get("contexts", ()))
    for first, second in zip(records, records[1:]):
        if second["command"][0]:
            known.add(digest((first["response"]["frame"][-1], second["command"])))
    return known


def play(submit, game, turn, seal, prepared, known, folder, bundle):
    token, rule, times = prepared
    machine = Trial(submit, known)
    wire = folder/(game+".jsonl.gz")
    require(bundle is None or not wire.exists(), "unresolved previous dispatch")
    sdk = PublicSDK(bundle, folder/(game+".sdk")) if bundle is not None else None
    previous = [0, -1, -1]
    group = None
    menu = Counter()
    with Exchange(wire, sdk, game) as stream:
        opening = dict(identity=seal, slot=turn, method=token["identity"]["claim"])
        raw = stream.step(0, previous, opening)
        event = "opening/"+digest((opening, raw))
        machine.start(21, event, data(game, seal, raw))
        study = Experiment(machine, rule, times, token["identity"])
        stream.close_step(0, dict(event=event, sequence=21, source=token["identity"]))
        reason = "budget"
        for step in range(1, BUDGET+1):
            available = raw["available_actions"]
            if raw["state"] != "NOT_FINISHED":
                reason = raw["state"]
                break
            cmd = schedule(step, game, previous, available)
            menu["opportunities"] += 1
            menu["ordinary"] += len(set(available).intersection(range(1, 6)))
            menu["click"] += int(6 in available)
            menu["isolated"] += int(7 in available)
            menu["repeat"] += int(previous[0] in available)
            if not cmd:
                reason = "insufficient_menu"
                break
            packet = study.preflight(cmd)
            raw = stream.step(step, cmd, packet)
            event = "measurement/"+digest([event, step, packet["issue"]["plan"]["seal"], raw])
            group = origin(machine.prior, raw, cmd, previous, group, event)
            closed = study.pay(event, group, data(game, seal, raw))
            stream.close_step(step, closed)
            previous = cmd
            if closed["closed"]["boundary"] != "continuous":
                reason = closed["closed"]["boundary"]
                break
        result = study.report()
        require(result["counts"]["commands"]+1 == stream.index, "unpaid or additional action")
    return dict(result, menu=menu, termination=reason, state=raw["state"], level=raw["levels_completed"],
                wire=file_digest(wire))


def run(source, panel, overlap, output, mode, bundle=None, seal=None):
    sealing = mode == "inspect"
    require((mode == "collect") == bool(bundle) and bool(seal) != sealing and file_digest(overlap) == PILOT,
            "invalid phase or changed historical overlap")
    if bundle:
        verify_bundle(bundle, roster()[0])
    if sealing:
        output.mkdir()
    folder = output/mode
    folder.mkdir()
    chosen = select(source, panel)
    pilot = json.loads(overlap.read_bytes())
    old = {g: contexts(source, pilot, g) for g in chosen}
    versions = {p: version(p) for p in ("arc-agi", "arcengine")}
    code = sources()
    with native(folder) as submit:
        proof = reconstitute(submit, source, panel)
        identity = dict(registration=REGISTERED, code=code, original=ARCHIVE, replay=PANEL,
                        overlap=PILOT, evidence=proof[0], chosen=chosen,
                        visible={k: digest(sorted(v)) for k, v in old.items()}, budget=BUDGET,
                        scope="pure", authority=False, versions=versions, pins=file_digest(PINS),
                        phase_region_version=1, phase_projection_version=0, method_protocol=7)
        bound = bind(output/"identity.json", identity, sealing)
        print("identity", bound, flush=True)
        if sealing:
            return
        require(bound == seal and chosen == CHOSEN, "wrong precommitment")
        games = {}
        for i, game in enumerate(chosen):
            result = play(submit, game, i, seal, proof, old[game], output, bundle)
            bind(output/(game+".json"), result, mode == "collect")
            games[game] = result
            print(game, result["counts"], result["termination"], flush=True)
    require(chosen == select(source, panel) and code == sources() and file_digest(overlap) == PILOT and
            file_digest(output/"identity.json") == seal, "mutated source or executable")
    report = dict(identity=seal, games={g: file_digest(output/(g+".json")) for g in chosen}, authority=False,
                  **summarize(games))
    print("report", bind(output/"report.json", report, mode == "collect"))


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("inspect", "collect", "review"))
    for name in ("source", "panel", "overlap", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--seal")
    args = p.parse_args()
    run(args.source, args.panel, args.overlap, args.output, args.mode, args.bundle, args.seal)

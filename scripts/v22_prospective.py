"""Public method observer. The only response on the solver pipe is an acknowledgement."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from resource import getrusage, RUSAGE_SELF
import sys
from tempfile import TemporaryFile
from time import monotonic_ns

# The native worker starts under python -I outside of the checkout.
# ruff: noqa: E402
ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "python/src")]

from scripts.v14_public_prefix import (ordered_event_paths, public_blob, read_public_file,
                                       receipt_boundary)
from scripts.v22_failure_algebra import require
from scripts.v22_meta_session import Session, configured, unpack
from tddesc_tools.toolchain import runtime_config


def read(public, name):
    return json.loads(read_public_file(public, name)[0])


def event_data(public, ref):
    require(re.fullmatch(r"e-[0-9a-f]{16}-c[0-9]{9,}", ref), "unknown event id")
    event = read(public, "events/"+ref+".json")
    require(event["event_id"] == ref and event["completion"] == "confirmed" and
            ref.endswith("-"+event["command_ref"]), "unconfirmed event")
    data = json.loads(public_blob(public, event["response_blob"]))
    action = event["action"]
    actual = data["action_input"]
    require(action["id"] == actual["id"] and
            (action["id"] != 6 or all(actual["data"][k] == action[k] for k in ("x", "y"))),
            "public response action mismatch")
    return event, data


def binding(action):
    return action["id"], action.get("x", -1), action.get("y", -1)


def continuous(prior, event, data, eligible):
    return (eligible and event["action"]["id"] != 7 and
            receipt_boundary(event, prior, data) == "continuous" and data["state"] == "NOT_FINISHED"
            and all(unpack(frame)[0] == unpack(prior["frame"][-1])[0] for frame in data["frame"]))


def decision(public, code, prior, event_id, *, prepared):
    require(re.fullmatch(r"c[0-9]{9,}", code), "bad command id")
    filename = code+".json"
    command = read(public, "commands/"+filename)
    require(command["command_id"] == code and command["sequence"] == int(code[1:]) and
            command["kind"] == "action" and command["before_ref"] == event_id and
            command["completion"] == ("prepared" if prepared else "confirmed"), "wrong dispatch phase")
    if prepared:
        require("response_blob" not in command and "event_id" not in command, "late issue")
    else:
        receipt = read(public, "events/"+command["event_id"]+".json")
        require(receipt["command_ref"] == code and receipt["response_blob"] == command["response_blob"]
                and receipt["dispatch"] == command["dispatch"], "unbound receipt")
    body = command["request_body"]
    require(sha256(body.encode()).hexdigest() == command["request_sha256"], "altered command")
    request = json.loads(body)
    raw = read_public_file(public, "decisions/"+filename)[0]
    previous = read(public, "events/"+event_id+".json")
    seal = command["dispatch"]
    require(seal["format"] == "public-action-dispatch/v1" and
            seal["before_response"] == previous["response_blob"] and
            seal["decision_sha256"] == sha256(raw).hexdigest() and
            command["prediction_ref"] == code and
            seal["prediction_sha256"] == read_public_file(public, "predictions/"+filename, digest=True)[0],
            "altered decision or prediction")
    selected = json.loads(raw)
    action = selected["action"]
    require(selected["command_id"] == code and selected["before_ref"] == event_id and
            command["path"] == "/api/cmd/ACTION"+str(action["id"]) and
            action["id"] in prior["available_actions"] and
            request["guid"] == prior["guid"] and request["game_id"] == prior["game_id"],
            "unbound command")
    for axis in ("x", "y"):
        require((axis in request) == (axis in action) == (action["id"] == 6)
                and request.get(axis) == action.get(axis), "crossed command coordinates")
    if action["id"] == 6:
        shape, _ = unpack(prior["frame"][-1])
        x, y = action["x"], action["y"]
        require(shape == (64, 64) and 0 <= x < 64 and 0 <= y < 64 and
                divmod(y*shape[1]+x, shape[1]) == (y, x), "unbound public screen")
    return binding(action), bool(selected.get("adjacent_effect")), command["request_sha256"]


def append(stream, row, *, durable=False):
    stream.write(json.dumps(row, separators=(",", ":"), allow_nan=False).encode()+b"\n")
    stream.flush()
    if durable:
        os.fsync(stream.fileno())


class Observer:
    def __init__(self, public, session, anchors):
        self.public, self.session, self.anchors = public, session, anchors
        self.prior = self.event_id = self.pending = None
        self.sequence = None

    def bind(self, kind, code, start, **extra):
        # A reader at the newest paid anchor must see the receipt and any
        # five-step review even if the next decision never reaches issue.
        if kind == "receipt":
            self.session.stream.flush()
        append(self.anchors, dict(kind=kind, command=code, step=self.session.steps,
                                  transcript=self.session.digest.hexdigest(), time_ns=monotonic_ns(),
                                  elapsed_ns=monotonic_ns()-start,
                                  process_peak_kib=getrusage(RUSAGE_SELF).ru_maxrss,
                                  **extra), durable=kind == "issue")

    def issue(self, code):
        start = monotonic_ns()
        require(self.prior and self.pending is None, "unbound or duplicate offer")
        command, eligible, request = decision(self.public, code, self.prior, self.event_id, prepared=True)
        require(int(code[1:]) == self.sequence+1, "command gap")
        self.session.issue(command, *unpack(self.prior["frame"][-1]))
        self.pending = code, command, eligible, request
        self.bind("issue", code, start, predecessor=self.event_id, request=request)

    def confirm(self, ref):
        start = monotonic_ns()
        event, data = event_data(self.public, ref)
        code, action = event["command_ref"], binding(event["action"])
        require(event["sequence"] == int(code[1:]) and event["before_ref"] == self.event_id and
                (self.sequence is None or event["sequence"] == self.sequence+1), "receipt gap")
        if action[0]:
            require(self.pending and self.pending[:2] == (code, action) and
                    self.pending[3] == event["request_sha256"], "wrong issued command")
            aligned = continuous(self.prior, event, data, self.pending[2])
            shape, image = unpack(data["frame"][-1])
            frames = tuple(unpack(f)[1] for f in data["frame"]) if aligned else (image,)
            self.session.settle(action, aligned, shape, frames)
            self.pending = None
        else:
            require(self.pending is None, "reset during action")
            self.session.start(*unpack(data["frame"][-1]))
        self.prior, self.event_id, self.sequence = data, ref, event["sequence"]
        self.bind("receipt" if action[0] else "reset", code, start, event=ref)


def serve(public, initial, gate, incoming, outgoing):
    folder = public/"method-observer"
    folder.mkdir()
    with ((folder/"ledger.jsonl").open("xb") as ledger, (folder/"bindings.jsonl").open("xb") as anchors,
          (folder/"costs.jsonl").open("xb") as costs):
        def profile(row):
            append(costs, dict(segment=session.segments, step=session.steps, **row))

        session = Session.observer(gate, ledger, live=True, profile=profile)
        observer = Observer(public, session, anchors)
        observer.confirm(initial)
        print("ready", file=outgoing, flush=True)
        for message in incoming:
            parts = message.rstrip("\n").split(" ")
            if parts == ["abort"]:
                # Preserve the signed prefix, including any unpaid command.
                # Only a normal end may publish a replayable final report.
                return False
            if parts == ["end"]:
                result = session.report()
                with (folder/"report.json").open("xb") as output:
                    append(output, dict(**result, native=gate.report()), durable=True)
                print("closed", file=outgoing, flush=True)
                return True
            require(len(parts) == 2, "bad observer frame")
            kind, value = parts
            if kind == "issue":
                observer.issue(value)
            elif kind == "confirm":
                observer.confirm(value)
            else:
                raise ValueError("unknown observer operation")
            print("recorded", file=outgoing, flush=True)
    raise ValueError("truncated observer stream")


def audit(public, gate):
    """Replay on recorded commands. Verify both the journal and the pre-dispatch anchors."""
    directory = public/"method-observer"
    claimed = read(directory, "report.json")
    with TemporaryFile() as replay, (directory/"bindings.jsonl").open("rb") as anchors:
        session = Session.observer(gate, replay, live=False)
        require(claimed.get("method_policy") == session.policy(),
                "different observer policy, replay with the original implementation")
        prior = ref = sequence = None
        last_ns = -1

        def check(kind, code, **expected):
            nonlocal last_ns
            row = json.loads(anchors.readline())
            require(row["kind"] == kind and row["command"] == code and
                    row["step"] == session.steps and row["time_ns"] >= last_ns and
                    row["transcript"] == session.digest.hexdigest() and
                    all(row[k] == v for k, v in expected.items()), "different signed method prefix")
            last_ns = row["time_ns"]

        for path in ordered_event_paths(public):
            event, data = event_data(public, path.stem)
            code, actual = event["command_ref"], binding(event["action"])
            require(event["before_ref"] == ref and event["sequence"] == int(code[1:]) and
                    (sequence is None or sequence+1 == event["sequence"]), "broken event chain")
            sequence = event["sequence"]
            if actual[0]:
                action, eligible, request = decision(public, code, prior, ref, prepared=False)
                require(action == actual and request == event["request_sha256"], "different payment")
                session.issue(action, *unpack(prior["frame"][-1]))
                check("issue", code, predecessor=ref, request=request)
                aligned = continuous(prior, event, data, eligible)
                shape, image = unpack(data["frame"][-1])
                frames = tuple(unpack(f)[1] for f in data["frame"]) if aligned else (image,)
                session.settle(action, aligned, shape, frames)
                check("receipt", code, event=path.stem)
            else:
                session.start(*unpack(data["frame"][-1]))
                check("reset", code, event=path.stem)
            prior, ref = data, path.stem
        require(not anchors.read(1), "excess observer anchors")
        replay.seek(0)
        with (directory/"ledger.jsonl").open("rb") as live:
            while block := replay.read(1 << 20):
                require(block == live.read(len(block)), "observer ledger drift")
            require(not live.read(1), "unmatched observer tail")
        result = session.report()
        require(claimed["prospective"] is True and claimed["authority"] is False and
                claimed["native"] == gate.report() and
                all(claimed[k] == v for k, v in result.items() if k != "prospective"),
                "method report drift")
        return result


if __name__ == "__main__":
    with configured(runtime_config(ROOT).with_name("action-category.toml")) as gate:
        closed = serve(Path(sys.argv[1]), sys.argv[2], gate, sys.stdin, sys.stdout)
    if not closed:
        sys.exit(1)

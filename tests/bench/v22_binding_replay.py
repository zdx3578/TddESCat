"""Send both entire adjacent receipts from each verified public archive to v22_binding_replay.jl."""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v22_role_prefix import EXPERIMENT, records, frame_text, require


def emit(row):
    frames = row["frame"]
    print(json.dumps(dict({k: v for k, v in row.items() if k != "frame"}, frames=len(frames)), separators=(",", ":")))
    for frame in frames:
        print(frame_text(frame))


def replay():
    src = EXPERIMENT / "final"
    games = json.loads((src/"summary.json").read_bytes())["captures"]
    eligible = steps = 0
    for game, checksum in sorted(games.items()):
        events = records(src/"public"/(game+".jsonl.gz"), checksum)
        before = last = None
        for issue in events:
            receipt, settlement = next(events), next(events)
            require(receipt["kind"] == "receipt" and settlement["kind"] == "settlement", "unpaired action")
            result = receipt["value"]
            if issue["kind"] != "reset":
                require(issue["kind"] == "dispatch" and before is not None, "missing prior public observation")
                steps += 1
                expected = result["action_input"]
                received = [expected["id"], expected["data"].get("x", -1), expected["data"].get("y", -1)]
                require(received == issue["value"]["action"], "action changed between issue and receipt")
                if settlement["value"]["aligned"]:
                    eligible += 1
                    print(game, steps, last, checksum)
                    emit(before)
                    emit(result)
            before = result
            last = steps
    require(steps == 1250 and eligible == 1235 and len(games) == 25, "incomplete source")


if __name__ == "__main__":
    replay()

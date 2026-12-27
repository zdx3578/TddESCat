"""Re-read actual public actions and settlements in archive order, without a solver."""
import gzip
import json
from pathlib import Path
import sys

from tests.bench.v21_quotient_live import Issue, RESET, digest, freeze, require, take, validate_reply
from tests.bench.v22_gain_tasks import population


def capture(archive):
    records = json.loads((archive/"summary.json").read_bytes())["captures"]
    require(records == population()["captures"] and len(records) == 25, "different task population")
    aligned = 0
    for name, expected in sorted(records.items()):
        path = archive/"public"/(name+".jsonl.gz")
        require(digest(path) == expected, "checksum")
        with gzip.open(path, "rb") as stream:
            step, prior = 0, None
            while step < 50:
                opening = prior is None or prior.current[0] in ("GAME_OVER", "WIN")
                if opening:
                    print("reset", name)
                    command, stamp = RESET, take(stream, "reset", step)
                else:
                    step += 1
                    stamp = take(stream, "dispatch", step)
                    require(stamp == freeze(stamp["decision"], prior), "invalid commitment")
                    command = tuple(stamp["action"])
                issue = Issue(step, command, stamp)
                if not opening:
                    print(issue.wire())
                reply = validate_reply(take(stream, "receipt", step), issue, prior)
                settlement = take(stream, "settlement", step)
                require(reply.aligned == settlement["aligned"], "boundary")
                print(reply.wire())
                aligned += reply.aligned
                prior = reply
            require(not stream.read(1), "trailing receipts")
    require(aligned == 1235, "wrong comparable history")


if __name__ == "__main__":
    capture(Path(sys.argv[1]))

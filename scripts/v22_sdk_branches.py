"""Native public SDK evidence for inputs originally captured with Arcade.make."""
from hashlib import sha256
import gzip
from importlib.metadata import version
import json
from time import time_ns

from scripts.v21_capture_identity import file_digest
from tests.bench.v21_quotient_live import grid_to_screen
from tests.bench.v21_unseen_protocol import Issue, RESET, canonical, require, validate_reply
from tests.bench.v21_unseen_stream import PublicSDK


def versions():
    return {key: version(key) for key in ("arc-agi", "arcengine")}


def issue_at(prefix, command, i, prior):
    wanted = tuple(prefix[i]["action"]) if i < len(prefix) else tuple(command)
    if i:
        require(prior.current[0] == "NOT_FINISHED" and 1 <= wanted[0] <= 6
                and wanted[0] in prior.menu and grid_to_screen(wanted, prior) == wanted, "illegal SDK branch")
    else:
        require(wanted == RESET, "missing Arcade.make")
    return Issue(i, wanted, {})


class TrialEnvironments:
    """One independent public wrapper per trial. Keep them alive for the identity check."""
    def __init__(self, bundle, out):
        self.bundle = bundle
        self.out = out
        self.opened = []

    def __enter__(self):
        return self

    def __exit__(self, *error):
        self.opened.clear()

    def capture(self, game, prefix, command, path, seal):
        prior = None
        # Acquire the receipt first. A repeated issue may neither create
        # another SDK session nor overwrite an existing observation.
        with gzip.open(path, "xb", compresslevel=5) as stream:
            sdk = PublicSDK(self.bundle, self.out/"sdk"/path.stem)
            for i in range(len(prefix)+1):
                issue = issue_at(prefix, command, i, prior)
                ticket = dict(source="PublicSDK", versions=versions(), arm=path.name, seal=seal,
                              game=game, step=i, command=list(issue.command))
                stream.write(canonical(dict(ticket=ticket, sent_ns=time_ns()))+b"\n")
                stream.flush()
                value = sdk.call(game, issue)
                stream.write(canonical(dict(reply=value, received_ns=time_ns(),
                                            digest=sha256(canonical(value)).hexdigest()))+b"\n")
                stream.flush()
                if i == 0:
                    require(all(sdk.environment is not other.environment for other in self.opened),
                            "public environment reused")
                    self.opened.append(sdk)
                prior = validate_reply(value, issue, prior)
                if i < len(prefix) and canonical(value) != canonical(prefix[i]["response"]):
                    break


def read_arm(game, prefix, command, path, seal):
    prior = None
    result = dict(arm=path.name, verified=0, sha256=file_digest(path))
    response = None
    with gzip.open(path, "rb") as stream:
        for i in range(len(prefix)+1):
            issue = issue_at(prefix, command, i, prior)
            request, reply = json.loads(next(stream)), json.loads(next(stream))
            expected = dict(source="PublicSDK", versions=versions(), arm=path.name, seal=seal,
                            game=game, step=i, command=list(issue.command))
            value = reply["reply"]
            require(request["ticket"] == expected and reply["received_ns"] >= request["sent_ns"]
                    and reply["digest"] == sha256(canonical(value)).hexdigest(), "crossed or changed SDK request")
            prior = validate_reply(value, issue, prior)
            if i == len(prefix):
                result.update(status="aligned" if prior.aligned else "boundary", receipt=reply["digest"])
                response = value
            elif canonical(value) != canonical(prefix[i]["response"]):
                fields = sorted(k for k in value.keys() | prefix[i]["response"].keys()
                                if k not in value or k not in prefix[i]["response"]
                                or canonical(value[k]) != canonical(prefix[i]["response"][k]))
                result.update(status="divergent", first=i, fields=fields)
                break
            else:
                result["verified"] += 1
        require(not stream.read(1), "duplicate SDK event")
    return result, response

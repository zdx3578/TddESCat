"""Freeze a visible, unmet method question before opening a separate SDK session."""
from contextlib import contextmanager
from copy import deepcopy
import gzip
from importlib.metadata import version
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import plan as public_plan
from scripts.v22_operational import digest, require
from scripts.v22_ordered_revisions import integrated
from tests.bench.check_effect_confirmation import changed
from tests.bench import v21_unseen_stream
from tests.bench.v21_unseen_stream import PublicSDK, append
from tests.bench.v21_unseen_protocol import Issue, validate_reply
from tests.bench.v21_quotient_live import grid_to_screen
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_ordered_panel import Trial, data, encode, native
from tests.bench.v22_revision_extension import surface_plan
from tests.bench.v22_task_cut import archive
from tests.bench.v22_visible_map_effects import old_contexts


GAME = "g50t-5849a774"
LIMIT = 10
REGISTERED = "8e9b4e887914e4c05b98c89d67202c7b04216934"


def origin(before, after, command, prior_command, prior_group, event):
    """A repeated command cannot create a second independent support here."""
    if not changed(before, after):
        return None
    return prior_group if tuple(command) == tuple(prior_command) else event


def choose(items, legal, historical):
    require(legal and all(type(n) is int and 1 <= n <= 5 for n in legal) and len(set(legal)) == len(legal)
            and [i["command"] for i in items] == [[n, -1, -1] for n in sorted(legal)], "missing menu entry")
    def rank(item):
        proposals = item["requests"]
        return (any(p["expected"] != p["closure"] for p in proposals),
                any(p["expected"] != p["previous"] for p in proposals), item["fresh"], -item["command"][0])
    options = [i for i in items if i["requests"] and i["command"] != historical]
    return max(options, key=rank, default=None)


def menu(machine):
    seq, before = machine.sequence+1, machine.previous
    frame = machine.prior["frame"][-1]
    items = machine.submit(dict(op="menu", sequence=seq))["items"]
    result = []
    for row in items:
        issued, ticket = row["plan"], row["ticket"]
        cmd = issued["command"]
        expected = surface_plan(machine.reads, machine.finite, frame, before, cmd, seq)
        require(ticket["capability"] == expected, "changed visible portfolio on prospective menu")
        plan, candidates, context, view = machine.state.predict(seq, before, cmd, frame, ticket)
        require(issued == plan, "post-labelled method question")
        old = {c["members"][0]: c["expected"] for c in integrated(plan)["calls"]}
        variant = deepcopy(machine.state.control)
        variant.before(seq, before, cmd, frame, ticket)
        control = {c["members"][0]: c["expected"] for c in integrated(variant.plan)["calls"]}
        requests = []
        for r in candidates.values():
            n = r["member"]
            lo, hi = view["limits"][n-1]
            require(lo < hi and lo <= r["expected"] <= hi, "forced or excluded query")
            trial = variant.attempts.get(n)
            alternative = trial[1] if trial else control.get(n)
            requests.append(dict(r, previous=old.get(n), closure=alternative,
                                 closure_probe=bool(trial and trial[2]), limits=[lo, hi]))
        result.append(dict(command=cmd, seal=issued["seal"], issue=digest(row), portfolio=expected["seal"],
                           context=context, fresh=context not in machine.state.known, requests=requests))
    return result


def bind(path, value, creating):
    if creating:
        with path.open("xb") as stream:
            stream.write((encode(value)+"\n").encode())
    require(path.read_text() == encode(value)+"\n", "different signed question or sealed trace")
    return file_digest(path)


# The initial HTTP transport returned a different opening reset flag
# before sending a single ordinary action. Lock every proposal and the full
# independent menu from that attempt before switching to the archive's SDK.
FIRST_QUESTION = "d98e012868be84081a184ba208b81308e9a8da5587ae61e3c2b140f9140afc1b"


@contextmanager
def session(bundle, folder):
    sdk = PublicSDK(bundle, folder/"sdk") if bundle else None
    prior = None
    received = 0

    def exchange(game, history, command, wire, seal):
        nonlocal prior, received
        start = received
        if sdk:
            with gzip.open(wire, "xb", compresslevel=2) as stream:
                for i in range(start, len(history)+1):
                    cmd = tuple(history[i]["action"] if i < len(history) else command)
                    require(i == 0 or grid_to_screen(cmd, prior) == cmd, "outside visible action set")
                    append(stream, "command", i, dict(action=cmd, seal=seal), durable=True)
                    issue = Issue(i, cmd, {})
                    value = sdk.call(game, issue)
                    append(stream, "receipt", i, value, durable=True)
                    prior = validate_reply(value, issue, prior)
                    if i < len(history):
                        require(value == history[i]["response"], "unmatched historical SDK prefix")
        opening = rechecks[0]
        with gzip.open(wire, "rb") as stream:
            for i in range(start, len(history)+1):
                sent = json.loads(next(stream))
                reply = json.loads(next(stream))
                cmd = tuple(history[i]["action"] if i < len(history) else command)
                require(sent["number"] == reply["number"] == i and sent["kind"] == "command" and
                        reply["kind"] == "receipt" and sent["value"] == dict(action=list(cmd), seal=seal) and
                        sent["time_ns"] <= reply["time_ns"], "unbound or misordered SDK command")
                require(i == 0 or grid_to_screen(cmd, opening) == cmd, "changed prior command availability")
                value = reply["value"]
                opening = validate_reply(value, Issue(i, cmd, {}), opening)
                if i < len(history):
                    require(value == history[i]["response"], "different SDK prefix in reopened wire")
            require(not next(stream, None), "extra physical action")
        if sdk:
            require(prior == opening, "different live and sealed SDK results")
        rechecks[0] = opening
        received = len(history)+1
        return dict(status="aligned" if opening.aligned else "boundary", verified=len(history),
                    received=received, sha256=file_digest(wire), receipt=digest(value)), value
    rechecks = [None]
    yield exchange


def run(output, familiar, bundle=None):
    # Replay reads only the sealed wire corpus. It never submits a second
    # physical request, nor promotes an omitted arm to measured evidence.
    source = population()["captures"][GAME]
    require(file_digest(familiar) == "f87bce173b205e36d1297ada7258e563929f4443a93290eb4549398d42146fca",
            "different registered context set")
    known = old_contexts(GAME) | set(json.loads(familiar.read_bytes())["games"][GAME]["contexts"])
    creating = bundle is not None
    root = output/"physical"
    diagnostics = output/("run" if creating else "review")
    if creating:
        from tests.bench.v21_quotient_live import verify_bundle
        verify_bundle(bundle, public_plan()[0])
        output.mkdir()
        root.mkdir()
    diagnostics.mkdir()
    frozen = dict(registered=REGISTERED, archive=source, game=GAME, limit=LIMIT, method_protocol=7,
                  adapter=file_digest(Path(v21_unseen_stream.__file__)), contexts=digest(sorted(known)),
                  first_question=FIRST_QUESTION,
                  packages={s: version(s) for s in ("arc-agi", "arcengine")})
    seal = bind(root/"identity.json", frozen, creating)
    history, inspected, asked = [], [], []
    stream = iter(archive(GAME, source))
    group = None
    with native(diagnostics) as submit, gzip.open(diagnostics/"events.jsonl.gz", "xt") as trace:
        machine = Trial(submit, known)
        # Move only along the archived prefix until a newly generated
        # obligation admits a different action. At the fork the original
        # successor and every later archived record stay outside the branch.
        event = digest([source, 0])
        reset = next(stream)
        history.append(dict(action=tuple(reset["action"]), response=reset["response"]))
        machine.start(0, event, data(GAME, source, reset["response"]))
        selected = None
        historical = None
        for record in stream:
            command = record["action"]
            seq = machine.sequence+1
            if machine.state.live.ordered.active:
                items = menu(machine)
                selected = choose(items, machine.prior["available_actions"], command)
                inspected.append(dict(sequence=seq, old=command, items=items, selected=selected))
                if selected:
                    historical = command
                    break
            issue = machine.issue(seq, command)
            event = digest([source, seq])
            group = event
            paid = machine.pay(event, group, data(GAME, source, record["response"]))
            print(encode(dict(sequence=seq, issue=issue, paid=paid)), file=trace)
            history.append(dict(action=tuple(command), response=record["response"]))
        declaration = dict(identity=seal, prefix=digest(history), samples=len(history)-1,
                           previous=machine.previous, menu=inspected)
        chain = bind(root/"declaration.json", declaration, creating)
        if selected:
            with session(bundle, root) as exchange:
                for index in range(LIMIT+1):
                    seq = machine.sequence+1
                    if index:
                        if machine.prior["state"] != "NOT_FINISHED" or not machine.state.live.ordered.active:
                            break
                        items = menu(machine)
                        selected = choose(items, machine.prior["available_actions"], None)
                        if not selected:
                            bind(root/"exhausted.json", dict(index=index, parent=chain, items=items), creating)
                            break
                    cmd = selected["command"]
                    issue = machine.issue(seq, cmd)
                    require(digest(issue) == selected["issue"], "chosen question differs from signed menu")
                    item = dict(sequence=seq, old=historical if not index else None, parent=chain,
                                menu=items, selected=selected, issue=issue, prefix=digest(history))
                    if not index:
                        require(digest({k: item[k] for k in ("issue", "menu", "sequence", "selected", "old")})
                                == FIRST_QUESTION, "different first opportunity after transport switch")
                    path = root/f"issued-{index}.json"
                    seal = bind(path, item, creating)
                    wire = root/f"query-{index}.jsonl.gz"
                    receipt, value = exchange(GAME, history, cmd, wire, seal)
                    require(file_digest(path) == seal and receipt["status"] in ("aligned", "boundary")
                            and receipt["verified"] == len(history), "different or unaligned public prefix")
                    event = "ordered-sdk/"+digest([seal, receipt["sha256"], receipt["receipt"]])
                    group = origin(machine.prior, value, cmd, history[-1]["action"], group, event)
                    closed = machine.pay(event, group, data(GAME, source, value))
                    print(encode(dict(sequence=seq, issue=issue, paid=closed)), file=trace)
                    require(len(closed["paid"]["ordered"]["results"]) == len(selected["requests"]),
                            "unsettled new question")
                    row = dict(sequence=seq, command=cmd, issue=seal, receipt=receipt, event=event, group=group,
                               boundary=closed["boundary"], program=closed["paid"]["ordered"],
                               totals=closed["check"]["capability"].get("values", {}).get("totals"),
                               hypotheses=selected["requests"])
                    chain = bind(root/f"settled-{index}.json", row, creating)
                    asked.append(row)
                    history.append(dict(action=tuple(cmd), response=value))
                    if receipt["status"] != "aligned":
                        break
        require(len(list(root.glob("query-*.jsonl.gz"))) == len(asked), "undeclared query")
        replay = machine.close()
    result = dict(scope="prospective_ordered_diagnostic", authority=False, registration=frozen,
                  historical_group="fixed_archive_proxy", selected=historical, inspected=inspected,
                  prefix_steps=declaration["samples"], actual=asked, state=replay, chain=chain)
    bind(output/"report.json", result, creating)
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("familiar", type=Path)
    parser.add_argument("--bundle", type=Path)
    options = parser.parse_args()
    answer = run(options.output, options.familiar, options.bundle)
    print(answer["scope"], answer["prefix_steps"], len(answer["actual"]), answer["chain"])

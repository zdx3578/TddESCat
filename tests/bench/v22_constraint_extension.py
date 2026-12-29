"""Check an older SDK pair with pre-action count constraints, without new actions."""
from pathlib import Path
import json

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview, observed_row
from scripts.v22_method_clients import clients
from scripts.v22_operational import action, digest, require
from scripts.v22_revision_bounds import screen
from tests.bench.v22_method_chains import Direct
from tests.bench.v22_projection_limits import envelope


def prior_readers(public, rows):
    live, direct = MethodReview(5), MethodReview(5)
    direct.library = Direct(5)
    for previous, row in zip(rows, rows[1:]):
        event = json.loads((public/"events"/(row["event"]+".json")).read_bytes())
        name = row["command"]+".json"
        decision = json.loads((public/"decisions"/name).read_bytes())
        payment = json.loads((public/"checks"/name).read_bytes())
        args = (event["sequence"], event["before_ref"], event["event_id"], payment["generated_methods"]["group"],
                list(row["action"]), previous["response"]["frame"][-1], row["response"]["frame"], True, decision, payment)
        live.simulate(*args)
        direct.simulate(*args)
    return live, direct


def projected_arms(declaration, prior, old, current, direct):
    target = declaration["reader"]
    results = []
    for choice in declaration["choices"]:
        cmd, before = list(action(choice["action"])), choice["before_ref"]
        requests, profile = clients(choice, before, cmd, prior, bounded=True)
        cap = choice["capability"]

        def original_query(key, n):
            return observed_row(prior, n, cmd, old.previous["command"], old.active[key], profile)

        kept, denied = screen(cap, choice["generated_methods"]["calls"], old.active, original_query)
        issued = [c for c in denied if c["id"] == target]
        require(len(issued) == 1 and all(c["id"] != target for c in kept), "original arm not uniquely excluded")
        challenge, = issued
        port, = challenge["members"]
        alternatives = {}
        for name, ledger in (("live", current), ("direct", direct)):
            plan = ledger.forecast(declaration["sequence"], before, cmd, prior, requests, profile)
            alternatives[name] = dict(calls=[c for c in plan["calls"] if c["purpose"] == "aggregate"
                                             and port in c["members"]],
                                      challenges=[c for c in plan["challenges"] if port in c["members"]])
        results.append(dict(command=cmd, admissible=envelope(cap, [port]), screened=challenge,
                            query=original_query(target, port), alternatives=alternatives, source=target))
    return results


def inspect(public, run, game, verifier):
    names = ("physical/commit.json", "physical/arm-0.jsonl.gz", "physical/arm-1.jsonl.gz", "native.jsonl",
             "native.jl", "review.json", "controls.json", "head.json", "request")
    pins = {name: file_digest(run/name) for name in names}
    prefix = verifier.original(public, game)
    manifest = verifier.freeze(public, run, prefix)
    rows, original = prefix[:2]
    live, direct = prior_readers(public, rows)
    pre = projected_arms(manifest["declaration"], rows[-1]["response"]["frame"][-1], original, live, direct)
    # The prospective experiment and the SDK results belong to the earlier
    # implementation. Never call its collection mode or add credit to it.
    records, _ = verifier.evidence(run, rows, game, manifest)
    checked = verifier.audit(run, prefix, manifest, records)
    require(checked == json.loads((run/"review.json").read_bytes()), "changed old SDK pair")
    results = []
    for choice, receipt in zip(pre, checked["results"], strict=True):
        actual = receipt["use"]["actual"]
        require(choice["command"] == receipt["command"] and
                choice["screened"]["expected"] == receipt["use"]["expected"], "unbound projection")
        value = choice["screened"]["answer"]["expected"]
        status = ("open" if value is None else "unknown" if actual is None else
                  "supported" if value == actual else "refuted")
        results.append(dict(choice, actual=actual, group=receipt["group"], status=receipt["use"]["status"],
                            alternative_status=status))
    require(pins == {name: file_digest(run/name) for name in names}, "source changed during review")
    return dict(scope="offline_recheck_of_previous_SDK_arms", actual_candidate_actions=0, original_credits=0,
                preregistered_new_policy=False, receipts=results, originals=pins, prefix=digest(rows),
                verifier=file_digest(Path(verifier.__file__)))


if __name__ == "__main__":
    import argparse
    # The verifier is supplied by the separate two-arm experiment.
    import v22_revision_extension

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("game")
    args = parser.parse_args()
    print(json.dumps(inspect(args.public, args.run, args.game, v22_revision_extension), sort_keys=True))

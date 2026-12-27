"""Send native permits through the ordinary Julia client and a loopback fault proxy."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "python/src"), str(ROOT / "scripts"), str(ROOT)]
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from scripts.v21_action_category import ACTION_OPERATIONS
from scripts.v22_authority import AuthorityAudit
from scripts.v22_native_traffic import completed_sessions
from scripts.v14_public_prefix import ordered_event_paths, public_blob


def recheck(public, *, damage=None):
    audit = AuthorityAudit(public)
    read = audit.read

    def altered(folder, key):
        row = read(folder, key)
        if folder == damage[0] and (str(key) == "c000000003" or folder.endswith("sessions")):
            row[damage[1]] = damage[2]
        return row

    if damage:
        audit.read = altered
        if damage[0] == "learning/authority/screened":
            screen = audit.screening

            def changed(slot):
                record, seal = screen(slot)
                record[damage[1]] = damage[2]
                return record, seal

            audit.screening = changed
    prior = None
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        name = event["command_ref"]
        decision = audit.read("decisions", name) if event["action"]["id"] else None
        audit.check(event, decision, prior)
        prior = json.loads(public_blob(public, event["response_blob"]))
    return audit.summary()


def verify(out):
    public = out/"coordinates"/"public"
    result = recheck(public)
    if result != dict(confirmed=3, actions=2, resets=1, checks=0, withdrawn=1, sessions=2, recovered=1, screened=1):
        raise ValueError("Wrong permission, withdrawal or settlement count")
    counterexamples = 0
    for path, damage in (("issued", {"session": 0, "freeze": 0, "review": 0, "issue": 0, "revision": 0,
                                     "command": [6, 1, 63], "decision_sha256": "", "prediction_sha256": "",
                                     "before": "other", "request": "", "remaining": 0, "witnesses": [1], "screened": ""}),
                         ("screened", {"slot": "other", "grants": [], "version": 0}),
                         ("closed", {"sequence": 0, "event": "other", "reply": [1, 5, 3, 2], "response": ""}),
                         ("sessions", {"before": "later", "reply": [1, 3, 99, 3], "sequence": 0})):
        for field, value in damage.items():
            try:
                recheck(public, damage=("learning/authority/"+path, field, value))
            except ValueError:
                counterexamples += 1
            else:
                raise ValueError(f"Corruption not detected in {path}/{field}")
    unknown = out/"drop"/"public"
    close = json.loads((unknown/"learning/authority/closed/c000000003.json").read_bytes())
    raw = json.loads((unknown/"commands/c000000003.json").read_bytes())
    if raw["completion"] != "outcome_unknown" or close["reply"] != [5, 3, 1, 0] or close["event"] is not None:
        raise ValueError("A missing receipt gained authority")
    terminal = json.loads((public/"commands/c000000006.json").read_bytes())
    if terminal["kind"] != "close_scorecard" or terminal["completion"] != "confirmed" or "dispatch" in terminal:
        raise ValueError("Missing administrative receipt")
    return dict(**result, counterexamples=counterexamples, quarantined=1, card_closed=1)


def verify_modes(out):
    sessions = completed_sessions((out/"julia.log").read_bytes(), ACTION_OPERATIONS, require_modes=True)
    counts = Counter()
    for session in sessions.values():
        counts.update({mode: item["requests"] for mode, item in session.get("authority_modes", {}).items()})
    # Three settled commands and one isolated dispatch. The two paths also
    # exercise a withdrawal and the reconstruction of an unfinished session.
    minimum = {"1": 2, "2": 4, "3": 4, "4": 4, "5": 3, "6": 1, "9": 1}
    if not all(counts[key] >= n for key, n in minimum.items()):
        raise ValueError("Missing authority paths in the live fault protocol")
    return dict(counts)


def main(out):
    from tests.protocol_stub.server import FaultStub, GAME_ID

    runtime = runtime_paths(ROOT)
    out.mkdir(parents=True, exist_ok=False)
    template = (ROOT/"config/bench_agent.toml").read_text()
    plans = []
    with ExitStack() as stack:
        stubs = {}
        for mode in ("coordinates", "drop"):
            public = out/mode/"public"
            public.mkdir(parents=True)
            proxy = stack.enter_context(FaultStub(out/mode/"stub", mode))
            stubs[mode] = proxy
            config = public/"agent.toml"
            config.write_text(template.replace("http://127.0.0.1:43191", proxy.url)
                              .replace("max_public_commands = 2", "max_public_commands = 12")
                              .replace('memory_enforcement = "cooperative"', 'memory_enforcement = "native_process"'))
            plans.append(dict(config=str(config), game=GAME_ID, mode=mode, public=str(public)))
        path = out/"plans.json"
        path.write_text(json.dumps(plans))
        # Other native suites can own the shared depot's precompilation
        # lock. This independent HTTP check never writes a new cache.
        command = julia_command(ROOT, runtime, "-O0", "--compiled-modules=existing",
                                str(ROOT/"tests/julia/v22_authority.jl"), str(path))
        with (out/"julia.log").open("xb") as log:
            result = subprocess.run(command, stdout=log, stderr=log, env=julia_environment(runtime), cwd=ROOT)
        counts = {}
        for mode, proxy in stubs.items():
            (out/mode/"network.json").write_text(json.dumps(proxy.trace))
            counts[mode] = [r["path"] for r in proxy.trace if r.get("backend_executed")]
        result.check_returncode()
    start = ["/api/scorecard/open", "/api/cmd/RESET"]
    if counts != dict(coordinates=start+["/api/cmd/ACTION6", "/api/cmd/RESET", "/api/cmd/ACTION7", "/api/scorecard/close"],
                      drop=start+["/api/cmd/ACTION1"]):
        raise ValueError("A dropped, withdrawn or replayed command was sent again")
    return dict(network=counts, audit=verify(out), authority_modes=verify_modes(out))


if __name__ == "__main__":
    # SDK startup may configure its logger when the stub module is imported.
    with redirect_stdout(sys.stderr):
        result = main(Path(sys.argv[1]).resolve())
    print(json.dumps(result))

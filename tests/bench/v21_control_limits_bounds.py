"""Bounds for one-stage control with a fixed goal and comparator. No game is opened."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path
import subprocess

from tests.bench import v21_target_control_dispatch as dispatch
from tests.bench import v21_target_control_grade as grade
from tests.bench.v21_control_archive import planned_cost
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_preimages import diagnose, physical
from tests.bench.v21_control_protocol import canonical, digest, eligible, legal, require, save, target_hits
from tests.bench.v21_control_register import open_game, verify
from tests.bench.v21_control_review import verified_game
from tests.bench.v21_target_control_freeze import native_members


PROOF = "b476979f174970d1985f2f09464f3e7cbfe3d2344c29e49aa3a97ec7d805627d"
MEMBERS = "08b139923a9108df8a70f64f964eb8e1a4122e64316f3f5f1bf7141c9ef73bb3"


def sdk():
    """Enumerate the public action parameter type once, without looking into any game."""
    from arcengine import GameAction, ComplexAction, SimpleAction
    types = {}
    require([a.value for a in GameAction] == list(range(8)), "changed public action IDs")
    for a in GameAction:
        simple = a.value != 6
        require(a.is_simple() == simple and a.action_type is (SimpleAction if simple else ComplexAction),
                "changed public command type")
        types[a.value] = a.name
    simple = SimpleAction.model_json_schema()["properties"]
    point = ComplexAction.model_json_schema()["properties"]
    require(set(simple) == {"game_id"} and set(point) == {"game_id", "x", "y"}
            and point["game_id"] == simple["game_id"], "new parameter or changed game identity")
    for axis in ("x", "y"):
        field = point[axis]
        require(field["type"] == "integer" and set(field) <= {"type", "title", "minimum", "maximum", "default"}
                and field["minimum"] == 0, "unknown bound")
    axes = [range(point[k]["maximum"]+1) for k in ("x", "y")]
    menu = []
    for y in axes[1]:
        for x in axes[0]:
            p = ComplexAction(x=x, y=y)
            require((x, y) == (p.x, p.y), "coordinate alias")
            menu.append((6, p.x, p.y))
    width, height = map(len, axes)
    require(len(set(menu)) == width*height, "parameter omission")
    return tuple(menu), dict(width=width, height=height, controls=types, simple=simple, point=point,
                             package=version("arcengine"), count=len(menu), order="y,x", digest=stamp(menu))


class Menus:
    def __init__(self):
        self.contacts, self.schema = sdk()

    @lru_cache(maxsize=64)
    def space(self, menu, width, height):
        require(len(set(menu)) == len(menu) and set(menu) <= set(range(1, 8)), "unrecognized action")
        commands = {(c, -1, -1) for c in menu if c in range(1, 6)}
        if 6 in menu:
            require((width, height) == (self.schema["width"], self.schema["height"]),
                    "SDK and registered frame parameter domains differ")
            commands.update(self.contacts)
        return frozenset(commands)

    def coverage(self, before, tested):
        menu = tuple(before.menu)
        domain = self.space(menu, before.width, before.height)
        require(len(tested) == len(set(tested)) and domain.issuperset(tested), "duplicate or out-of-scope probe")
        for cmd in tested:
            require(legal(list(cmd), before) == cmd, "changed command encoding")
        available = sum(c in range(1, 6) for c in menu)
        observed = sum(c[0] != 6 for c in tested)
        simple = available-observed
        return dict(allowed=len(domain), ordinary=available, points=len(domain)-available,
                    tested=len(tested), untried_simple=simple, untried_click=len(domain)-len(tested)-simple,
                    isolated=int(7 in menu))


def limits(bits):
    """Return measured, ordinary optimistic and additionally boundary-as-unknown bounds."""
    rival, any_hit, unseen, missing, boundary = bits
    require(len(bits) == 5 and set(bits) <= {0, 1}, "bad coverage atom")
    lower = bool(not rival and any_hit)
    upper = bool(lower or (not rival and (unseen or missing)))
    optimistic = bool(upper or (not rival and boundary))
    return int(lower)+2*int(upper)+4*int(optimistic)


def bound_native(atoms, gap, root):
    require(atoms and len(atoms) == len(set(atoms)), "empty or repeated truth table")
    script = Path(__file__).with_suffix(".g")
    payload = " ".join(str(v) for atom in atoms for v in atom)+"\n"
    cmd = [gap, "-l", root, "-K", "640m", "-o", "576m", "-b", "-q", "-r", "-A", "--quitonbreak",
           "--alwaystrace", script]
    proc = subprocess.run(cmd, input=payload, capture_output=True, text=True, check=True)
    runtime, answers = proc.stdout.splitlines()
    require(runtime.startswith("native ") and not proc.stderr
            and answers == "".join(str(limits(a)) for a in atoms), "CAP bound disagreement")
    return dict(atoms=atoms, codes=answers, versions=runtime.split()[1:], driver=digest(script))


def disposition(before, cmd, reply):
    if cmd[0] == 7:
        return "isolated"
    if reply is None:
        return "missing"
    if eligible(before, cmd, reply):
        return "continuous"
    if reply.header["full_reset"]:
        return "reset"
    if reply.header["state"] != "NOT_FINISHED":
        return "terminal"
    if before.state[1] != reply.state[1]:
        return "level"
    return "shape"


class Evidence:
    def __init__(self):
        self.ids = {}
        self.multiplicity = Counter()
        self.atoms = {}
        self.fibers = Counter()

    def members(self, target, rival, reply):
        binding = []
        for x, y, _, b in target:
            i = x+y*rival.width
            triple = b, reply.image[i], rival.image[i]
            index = self.ids.setdefault(triple, len(self.ids))
            self.multiplicity[index] += 1
            binding.append(index)
        return binding

    def quotient(self, bits):
        index = self.atoms.setdefault(bits, len(self.atoms))
        self.fibers[index] += 1
        return index, limits(bits)

    def certify(self, path, gap, root):
        members = native_members(list(self.ids), gap, root)
        envelope = bound_native(list(self.atoms), gap, root)
        require(members["versions"] == envelope["versions"], "different CAP runtimes")
        save(path, dict(members=members, multiplicity=self.multiplicity, envelope=envelope, fibers=self.fibers))
        return dict(versions=envelope["versions"], proof=digest(path), cases=sum(self.fibers.values()),
                    groups=len(self.atoms), claims=sum(self.multiplicity.values()), readings=len(self.ids))


def envelope(item, rows, coverage, evidence):
    """One measured candidate may satisfy many sites. Never mix different candidates."""
    states = Counter(r["status"] for r in rows)
    rival = next(r for r in rows if r["command"] == item.baseline)
    require(rival["status"] == "continuous" and not states["isolated"], "not a fixed comparable pair")
    shared = bool(rival["hits"])
    eligible_rows = [r for r in rows if r["command"] != item.baseline and r["status"] == "continuous"]
    n = len(item.target)
    successes = [r["command"] for r in eligible_rows if len(r["hits"]) == n]
    covered = set().union(*(r["hits"] for r in eligible_rows))
    missing = sorted(set(range(n)) - covered)
    pending = coverage["untried_click"]+coverage["untried_simple"]
    boundary = len(rows)-states["continuous"]-states["missing"]
    bits = tuple(map(int, (shared, bool(successes), pending > 0, states["missing"] > 0, boundary > 0)))
    atom, code = evidence.quotient(bits)
    reason = ("blocked" if shared else "measured" if successes else
              "unknown" if pending or states["missing"] or boundary else "exhausted")
    counts = Counter(coverage)
    counts.update(groups=1, lower=code & 1, upper=(code >> 1) & 1, optimistic=(code >> 2) & 1,
                  boundaries=boundary, boundary_groups=int(bool(boundary)), missing=states["missing"])
    counts[reason] += 1
    if not shared and not successes:
        issue = "missing_site" if missing else "no_common_command"
        counts[reason+"_"+issue] += 1
        counts["remaining_probes"] += pending
        counts["pending_clicks"] += coverage["untried_click"]
        counts["pending_simple"] += coverage["untried_simple"]
    return dict(atom=atom, code=code, verdict=reason, coverage=coverage, status=states,
                hits=successes, blocked=shared, missing_members=missing, counts=counts)


def read_branches(item, replies, sources, evidence):
    rival = replies[item.baseline]["receipt"]
    rows = []
    for cmd, data in replies.items():
        reply = data["receipt"] if data["status"] == "ok" else None
        status = disposition(item.before, cmd, reply)
        row = dict(command=cmd, source=sources[cmd], status=status,
                   receipt=reply.fingerprint().hex() if reply else None)
        if status == "continuous":
            row.update(hits=sorted(target_hits(item.target, reply)),
                       readings=evidence.members(item.target, rival, reply))
        rows.append(row)
    return rows


def cost_floor(counts, eligible, cutoff):
    """Necessary cost to establish an impossibility by exhaustive probing alone.

    Every unfinished candidate is optimistically assumed useful for the limit.
    To lower that limit by one, all unmeasured points of one open question must
    be disproved. A measured boundary does not prove a negative at that point.
    """
    need = (counts["groups"]*cutoff+99)//100
    shortfall = max(0, need-counts["lower"])
    eliminate = max(0, counts["optimistic"]-need+1)
    population = len(eligible)
    costs = {k: sum(sorted(c[k] for c in eligible)[:eliminate]) for k in ("sessions", "prefix_receipts")}
    chain = sorted(eligible, key=lambda c: (c["prefix_receipts"]+c["sessions"], c["sessions"]))
    fastest = sum(chain[:eliminate], Counter())
    return dict(percent=cutoff, need=need, demonstrated_lower=counts["lower"], shortfall=shortfall,
                impossible=counts["optimistic"] < need, deficit=max(0, need-counts["optimistic"]),
                to_disprove=eliminate, exhaustible=population,
                minimum_costs=costs if eliminate <= population else None,
                shortest_by_receipts=fastest if eliminate <= population else None)


class Census:
    def __init__(self):
        self.menus = Menus()
        self.evidence = Evidence()
        self.totals = defaultdict(Counter)
        self.buckets = defaultdict(Counter)
        self.games = defaultdict(Counter)
        self.replay = Counter()
        self.remaining = []
        self.scope = Counter()
        self.first = {}
        self.effects = Counter()

    def visit(self, item, signed, results, plan_id, fresh, binding, frames, archived):
        self.scope.update(issued=1, prior=len(results), extra=len(fresh),
                          isolated_taken=int(item.action[0] == 7), isolated_menu=int(7 in item.before.menu))
        header = dict(game=item.capture, step=item.step, prefix=frames[item.index-1].chain, plan=plan_id,
                      menu=item.before.menu, command=item.action, baseline=item.baseline, target=item.target)
        if not item.comparable:
            reason = "original_boundary" if item.target else "no_goal"
            self.scope.update([reason])
            return dict(header, status=reason, active=disposition(item.before, item.action, item.receipt),
                        comparator=disposition(item.before, item.baseline, item.rival) if item.target else None)
        self.scope.update(fixed=1, fixed_extra=len(fresh), fixed_prior=len(results))
        old = physical(item, signed, results)
        old["plan"] = plan_id
        require(canonical(dict(**old, **diagnose(old))) == canonical(next(archived)),
                "physical membership differs from original reference")
        require(item.rival == results[item.baseline]["receipt"] and item.receipt == results[item.action]["receipt"]
                and not set(results).intersection(fresh), "changed physical comparison")
        fresh_sources = {tuple(t["command"]): t["roles"] for t in binding["branches"] if not t["original"]}
        require(set(fresh_sources) == set(fresh), "unregistered extra contact")
        roles = {**dict.fromkeys(results, ["old"]), **fresh_sources}
        commands = read_branches(item, {**results, **fresh}, roles, self.evidence)
        active = [a for a in binding["answers"] if a["kind"] == "fixed"]
        require(len(active) == 1 and active[0]["target"] == stamp(item.target), "different original question")
        chosen = tuple(active[0]["command"])
        require(chosen in roles and (chosen in results or "fixed.active" in roles[chosen]), "wrong extension")
        panels = dict(old=commands[:len(results)],
                      directed=[r for r in commands if r["command"] in results or r["command"] == chosen],
                      observed=commands)
        observations = {}
        for panel, rows in panels.items():
            coverage = self.menus.coverage(item.before, [r["command"] for r in rows])
            view = envelope(item, rows, coverage, self.evidence)
            counts = view["counts"]
            observations[panel] = view
            self.totals[panel].update(counts)
            self.buckets[panel+(".point" if coverage["points"] else ".simple")].update(counts)
            if panel == "observed":
                self.games[item.capture].update(counts)
                self.first.setdefault(view["verdict"], [item.capture, item.step])
                if view["verdict"] == "unknown":
                    pending = counts["remaining_probes"]
                    replay = planned_cost(frames, item, pending)
                    self.replay.update(replay)
                    if pending and not counts["boundaries"] and not counts["missing"]:
                        self.remaining.append(replay)
        for r in commands[len(results):]:
            group = "directed" if r["command"] == chosen else "incidental"
            self.effects.update([group, group+"_"+r["status"]])
            if r["status"] == "continuous" and len(r["hits"]) == len(item.target):
                self.effects[group+"_reached"] += 1
                if not observations["observed"]["blocked"]:
                    self.effects[group+"_strict"] += 1
        return dict(header, status="fixed", directed=chosen, commands=commands, panels=observations)


def audit(args):
    registration = dispatch.gate(args.stage/"frozen", args.stage/"queries", args.stage/"verified.json", PROOF)
    tables = dispatch.group(args.stage/"frozen")
    history = verify(args.old, grade.OLD, args.joint)
    require(list(tables) == history["games"] and history["mode"] == "replay-all"
            and digest(args.members) == MEMBERS, "different original menu")
    archived = records(args.members)
    census = Census()
    args.output.mkdir(parents=True)
    result = args.output/"openings.jsonl.gz"
    with writer(result) as emit:
        for game in history["games"]:
            frames, original = open_game(args.old, history, args.joint, game)
            plan = dispatch.plan_for(tables[game], frames, [t[0] for t in original])
            fresh = grade.collect(args.stage/"sdk", game, PROOF, frames, plan)[0] if plan else {}
            root = args.old/"games"/game
            pointer = read(root/"complete.json")
            name = pointer["attempt"]
            require(name.startswith("attempt-") and Path(name).name == name, "unbound history")

            def process(item, signed, replies, plan_id):
                binding = tables[game][item.step-1]
                emit(census.visit(item, signed, replies, plan_id, fresh.pop(item.step, {}), binding, frames, archived))

            status = verified_game(root/name, game, grade.OLD, frames, original, process)
            require(pointer == status and not fresh, "incomplete measurements")
            print(game, dict(census.scope), flush=True)
    require(next(archived, None) is None and census.scope["fixed"] == 4220
            and census.scope["issued"] == registration["totals"]["issues"]
            and census.scope["prior"] == 23100 and census.scope["extra"] == registration["totals"]["sessions"]
            and census.totals["old"]["lower"] == 3422 and census.totals["directed"]["lower"] == 3426,
            "different fixed control reference")
    proof = census.evidence.certify(args.output/"proof.json", args.gap, args.gap_root)
    require(proof["versions"] == registration["native"], "different CAP runtime")
    observed = census.totals["observed"]
    data = dict(schema="public.fixed.single-command.v1", source=digest(Path(__file__)),
                old=grade.OLD, extra=PROOF, original_members=MEMBERS, readings=digest(result),
                native=proof, sdk=census.menus.schema, scope=census.scope, totals=census.totals,
                effects=census.effects, types=census.buckets, games=census.games,
                replay=census.replay, first=census.first,
                gates=[cost_floor(observed, census.remaining, t) for t in (90, 95)])
    save(args.output/"bounds.json", data)
    print(digest(args.output/"bounds.json"), dict(observed), data["gates"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("joint", "old", "members", "stage", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--gap", required=True)
    parser.add_argument("--gap-root", required=True)
    audit(parser.parse_args())

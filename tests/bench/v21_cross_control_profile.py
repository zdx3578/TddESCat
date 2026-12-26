"""Replay relative exchanges from prefix pixels, then join the sealed interventions for diagnosis."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import gcd
from pathlib import Path

from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save
from tests.bench.v21_cross_control_protocol import PUBLIC


def free(menu):
    return sorted({c for c in menu if c in range(1, 6)})


@dataclass(frozen=True)
class Measured:
    members: tuple
    step: int
    command: tuple
    content: int
    substrate: int
    offset: tuple
    size: int


def exchanged(prior, after, width, step, action):
    """Recover each complete directed relation by translating the two sets, with no source ordering."""
    require(len(prior) == len(after) and width > 0 and len(prior) % width == 0, "changed screen")
    if not 1 <= action[0] <= 5 or prior == after:
        return []
    groups = defaultdict(set)
    for i, pair in enumerate(zip(prior, after, strict=True)):
        if pair[0] != pair[1]:
            groups[pair].add((i % width, i // width))
    colors = Counter(after)
    count = sum(map(len, groups.values()))
    roles = []
    for (u, v), departed in groups.items():
        arrived = groups.get((v, u))
        if not arrived or len(arrived) != len(departed) or colors[u] > colors[v]:
            continue
        x0, y0 = min(departed)
        x1, y1 = min(arrived)
        dx, dy = x1-x0, y1-y0
        if {(x+dx, y+dy) for x, y in departed} != arrived:
            continue
        members = tuple(sorted(arrived, key=lambda p: p[1]*width+p[0]))
        roles.append(Measured(members, step, tuple(action), u, v, (dx, dy), count))
    return roles


def proposal(role, menu, action, direction, screen, width):
    if role.command[0] not in menu or action[0] not in menu:
        return None
    require(tuple(action[1:]) == (-1, -1) and role.command[1:] == (-1, -1) and direction in range(4),
            "port has arguments or invalid turn")
    x, y = role.offset
    dx, dy = ((x, y), (-y, x), (-x, -y), (y, -x))[direction]
    payload = {}
    origin = role.members[0]
    shape = []
    for a, b in role.members:
        i, j = b*width+a, (b+dy)*width+a+dx
        if (not 0 <= a+dx < width or not 0 <= j < len(screen)
                or screen[i] != role.content or screen[j] != role.substrate):
            return None
        payload[i], payload[j] = role.substrate, role.content
        shape.append((a-origin[0], b-origin[1]))
    require(len(payload) == 2*len(shape), "overlapping destination")
    key = menu.index(role.command[0]), menu.index(action[0]), direction
    binding = key, tuple(shape), role.offset, role.content, role.substrate
    return key, binding, (dx, dy), payload


def readings(role, direction, screen, local, written, experienced, observed):
    dx, dy = role.offset
    stride = gcd(dx, dy)
    a, b = dx//stride, dy//stride

    def extent(x, y):
        projections = [i*x+j*y for i, j in role.members]
        return 1+max(projections)-min(projections)

    width, height = extent(a, b), extent(-b, a)
    n = len(role.members)
    return dict(experienced=experienced, observed_here=observed, continues=direction == 0,
                reverses=direction == 2, partial=bool(local.keys() & written.keys()), has_local=bool(local),
                multiple_members=n > 1, complete_colour=screen.count(role.content) == n,
                same_axis=direction in (0, 2), full_exchange=role.size == 2*n,
                rectangular=width*height == n, matching_stride=width == stride, touches=width >= stride,
                symmetric=width == height, horizontal_component=a != 0, diagonal=bool(a and b))


def match(probe, guard):
    return guard.items() <= probe.items()


def cells(entries, width):
    return {x+y*width: b for _, x, y, _, b in entries}


class History:
    def __init__(self):
        self.screen, self.menu, self.roles, self.width = b"", [], [], 0
        self.first_command, self.first_program, self.first_binding = {}, {}, {}
        self.tried = set()
        self.failures = defaultdict(list)

    def settle(self, command, reply, pending):
        after = bytes.fromhex(reply["image"])
        step = reply["step"]
        if reply["continuous"]:
            require(command[0] in range(1, 7) and reply["width"] == self.width and len(after) == len(self.screen),
                    "invalid ordinary receipt")
            self.first_command.setdefault(command, step)
            self.tried.add(command)
            for role in self.roles:
                for d in range(4):
                    trial = proposal(role, self.menu, command, d, self.screen, self.width)
                    if trial is None:
                        continue
                    p, b, _, effect = trial
                    if all(after[i] == value for i, value in effect.items()):
                        self.first_program.setdefault(p, step)
                        self.first_binding.setdefault(b, step)
            for action, key, feature, effect in pending:
                require(action == command, "learning from unissued intervention")
                if any(after[i] != value for i, value in effect.items()):
                    self.failures[key].append((step, feature))
            self.roles = exchanged(self.screen, after, self.width, step, command)
        else:
            self.roles = []
            self.tried.clear()
            self.failures.clear()
        self.screen, self.menu, self.width = after, free(reply["menu"]), reply["width"]

    def confirm(self, program, local, command):
        b = program["bindings"]
        powers = b["quarter_turns"]
        roles = [r for r in self.roles if r.step == b["reader"] and r.content == b["content"]
                 and r.substrate == b["substrate"] and r.members == tuple(map(tuple, b["members"]))
                 and r.offset == tuple(b["offset"]) and r.command == tuple(b["previous"])]
        require(len(roles) == 1 and tuple(b["command"]) == command, "no observed local exchange")
        role = roles[0]
        item = proposal(role, self.menu, command, powers, self.screen, self.width)
        require(item is not None, "inapplicable target displacement")
        key, binding, offset, writes = item
        require(key == (b["old_port"], b["new_port"], powers) and offset == tuple(b["transform"]),
                "destination, menu order or relative turn changed")
        first = self.first_command.get(command)
        require((program["first_binding"], program["first_program"], program["first_command"]) ==
                (self.first_binding.get(binding), self.first_program.get(key), first), "changed local exposure")
        probe = readings(role, powers, self.screen, local, writes, first is not None, command in self.tried)
        condition = program["conditions"]
        if b["arm"] == "revised":
            guard = condition["guard"]
            require(match(probe, guard), "unverified guard")
            require(not any(match(p, guard) for _, p in self.failures[key]), "used contradicted guard")
        else:
            require("guard" not in condition, "guarded broad arm")
        return key, probe, writes

    def commitment(self, issue, table, programs, probe, used):
        """Check BEFORE the current reply. Only facts on the dispatched command can alter local evidence."""
        require(self.screen.hex() == issue["before"] and free(issue["menu"]) == self.menu and
                table["prefix"] == issue["prefix"], "different causal prefix")
        pending = []
        for arm in ("shared", "revised"):
            for mod in table["delta"].get(arm, []):
                i = mod["index"]
                authored = mod["forecast"]
                old = issue["local"]["forecasts"][i]
                cmd = tuple(authored["command"])
                local = cells(old["edits"]+old["held"], self.width)
                issued = cells(old["edits"], self.width)
                require(old["status"] != "hold" and authored["status"] == "write"
                        and authored["held"] == old["held"] and set(old["reads"]) <= set(authored["reads"]),
                        "altered hold, unsupported status or lost dependency")
                ingredients = [programs[k] for k in authored["programs"]]
                require(ingredients, "new issue lacks application")
                features = []
                size = 0
                for program in ingredients:
                    b = program["bindings"]
                    address = b["arm"], b["stream"], b["step"], b["prefix"]
                    require(address == (arm, issue["stream"], issue["step"], issue["prefix"])
                            and b["reader"] in authored["reads"] and program["id"] not in used,
                            "application drift or reused evidence")
                    used.add(program["id"])
                    key, feature, writes = self.confirm(program, local, cmd)
                    require(not any(i in local and local[i] != v for i, v in writes.items()),
                            "overrode explicit local commitment")
                    require(writes.keys()-local.keys(), "no additional read")
                    features.append(feature)
                    size += len(writes)
                    for site, v in writes.items():
                        require(issued.setdefault(site, v) == v, "conflicting role assignments")
                    if arm == "shared" and cmd == tuple(issue["action"]):
                        pending.append((cmd, key, feature, writes))
                require(cells(authored["edits"], self.width) == issued, "extra, absent or incompatible writes")
                offer = dict(arm=arm, game=issue["game"], step=issue["step"], command=cmd,
                             index=i, ids=authored["programs"], raw=size, local_status=old["status"],
                             added=len(issued)-len(old["edits"]), exposure=labels(ingredients),
                             prior_tried=cmd in self.tried, local_reads=len(local),
                             features=features, selected=authored["command"] == issue["local"]["selected"],
                             control=authored["command"] == issue["baseline"],
                             executed=authored["command"] == issue["action"])
                probe(offer)
        return pending


def labels(ingredients):
    result = {}
    for field in ("first_program", "first_binding", "first_command"):
        earlier = [v[field] is not None for v in ingredients]
        result[field] = "before" if not any(earlier) else "after" if all(earlier) else "mixed"
    return result


def verify_prefix(root, inputs, output):
    registry = read(inputs/"inputs.json")
    require(digest(inputs/"inputs.json") == digest(root/"inputs.json") and
            registry["public"] == digest(root/"public"/"public.jsonl.gz") == PUBLIC,
            "changed target stream identity")
    rows = records(root/"public"/"public.jsonl.gz")
    programs = {}
    for item in records(root/"programs"/"programs.jsonl.gz"):
        require(item["id"] == stamp({k: v for k, v in item.items() if k != "id"}) and
                item["id"] not in programs, "duplicate or changed program identity")
        programs[item["id"]] = item
    forecasts = records(root/"frozen"/"readings.jsonl.gz")
    totals = Counter()
    used = set()

    def emit(offer):
        counts = dict(offers=1, applications=len(offer["ids"]), raw=offer["raw"], added=offer["added"],
                      enacted=int(offer["executed"]))
        totals.update({offer["arm"]+"_"+k: v for k, v in counts.items()})
        write(offer)

    with writer(output) as write:
        for i, game in sorted(registry["names"].items(), key=lambda v: int(v[0])):
            filename = i+".jsonl.gz"
            path = inputs/filename
            require(digest(path) == registry["files"][filename], "changed source")
            data = records(path)
            header = next(data)
            if header["batch"] != "joint":
                continue
            history = History()
            for issue in data:
                cmd = tuple(issue["command"])
                pending = []
                if cmd[0] != 0:
                    row = next(rows)
                    require((game, int(i), issue["step"], list(cmd)) ==
                            (row["game"], row["stream"], row["step"], row["action"]), "unbound dispatch")
                    pending = history.commitment(row, next(forecasts), programs, emit, used)
                    totals["issues"] += 1
                # Only now is the aligned reply consumed.
                response = next(data)
                require(response["kind"] == "reply" and issue["step"] == response["step"], "unbound response")
                history.settle(cmd, response, pending)
    require(next(rows, None) is next(forecasts, None) is None and used == programs.keys(),
            "unused issue or application")
    return totals

def provisional(groups):
    result = {}
    for label, group in groups.items():
        counts = dict(group)
        for metric in ("added_correct", "added_wrong", "exact_lost", "exact_gained"):
            counts[metric] = group[metric]
        result[label] = counts
    return result


def summarize(changes, offers):
    by_address = {}
    for row in records(offers):
        key = row["game"], row["step"], row["index"], row["arm"]
        require(key not in by_address, "duplicate transfer signature")
        by_address[key] = row
    observed, seen, touched, first = set(), set(), set(), {}
    groups = defaultdict(Counter)
    for item in records(changes):
        arm = item["arm"]
        key = item["game"], item["step"], item["index"], arm
        panel = item["panel"]
        require((panel, key) not in seen and panel in ("historical", "fresh"), "duplicate effect")
        seen.add((panel, key))
        c = Counter(item["counts"])
        c.update(changed_target=int(item["target_change"]), fixed=int(item["fixed"]),
                 unmatched=int(not item["matched"]))
        filters = ["all", "game."+item["game"]]
        if arm != "projection":
            offer = by_address[key]
            require(offer["command"] == item["command"], "mixed effect identity")
            if panel == "historical":
                observed.add(key)
                if item["target_change"]:
                    touched.add(key)
            if item["eligible"]:
                require(offer["added"] == c["added_writes"] and not c["withdrawn_writes"],
                        "incorrect changed write ledger")
                c.update(all_added_correct=int(c["added_wrong"] == 0), any_added_correct=int(c["added_correct"] > 0))
            filters.extend(name+"."+label for name, label in offer["exposure"].items())
            filters.extend(("original."+str(offer["executed"]), "local."+offer["local_status"],
                            "seen_since_boundary."+str(offer["prior_tried"])))
            if offer["executed"]:
                filters.append("anchor")
            elif offer["control"]:
                filters.append("rival")
            else:
                filters.append("alternative")
        if item["eligible"]:
            c.update(old_exact=item["old"]["exact"], new_exact=item["new"]["exact"])
        for label in filters:
            groups[panel+"."+arm+"."+label].update(c)
        for name in ("new_hold_correct", "new_hold_wrong", "added_correct", "added_wrong", "target_new_correct",
                     "target_new_wrong", "exact_gained", "exact_lost"):
            if c[name]:
                address = [item["game"], item["step"], item["index"], item["command"]]
                for bucket in ("all", item["game"]):
                    first.setdefault(panel+"."+arm+"."+bucket+"."+name, address)
    require(observed == by_address.keys() and all(("fresh", key) in seen for key in touched),
            "change without archived or prescribed physical outcome")
    return dict(groups=provisional(groups), first_in_issue_order=first)


def run(args):
    root = args.root
    args.output.mkdir(parents=True)
    frozen = read(root/"frozen"/"frozen.json")
    checks = read(root/"audit"/"summary.json")
    effects = root/"audit"/"changes.jsonl.gz"
    proof = read(root/"verified.json")
    require(digest(effects) == checks["artifacts"]["changes.jsonl.gz"]
            and digest(root/"verified.json") == checks["verified"]
            and digest(root/"frozen"/"frozen.json") == proof["frozen"]
            and digest(root/"frozen"/"readings.jsonl.gz") == frozen["output"]["readings.jsonl.gz"]
            and digest(root/"programs"/"programs.jsonl.gz") == frozen["submitted"]["programs"],
            "unregistered sealed source")
    offers = args.output/"applications.jsonl.gz"
    totals = verify_prefix(root, args.inputs, offers)
    report = summarize(effects, offers)
    data = dict(source=digest(Path(__file__)), frozen=proof["frozen"], verified=checks["verified"],
                inputs=digest(root/"inputs.json"), offers=digest(offers), effects=digest(effects), totals=totals,
                **report)
    save(args.output/"summary.json", data)
    print(totals, digest(args.output/"summary.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "inputs", "output"):
        parser.add_argument(name, type=Path)
    run(parser.parse_args())

"""Rebuild quotes using only prices from strictly earlier, independent confirmation groups."""
from collections import defaultdict

from scripts.v20_target_audit import require
from scripts.v21_origin_forecasts import forecast, grade, period
from tests.bench.v14_computation_process import canonical


def twice_median(values):
    rows = sorted(values)
    return rows[(len(rows) - 1)//2] + rows[len(rows)//2]


class OriginPrices:
    def __init__(self, version=2):
        require(type(version) is int and version in (2, 3), "Unknown origin price protocol")
        self.version = version
        self.groups = set()
        self.pending = defaultdict(list)
        self.closed = {}

    def start(self, group, machine):
        require(set(machine) == {"machine", "cpu", "julia", "threads", "optimization", "word"}
                and all(type(machine[k]) is str and machine[k] for k in ("machine", "cpu", "julia"))
                and all(type(machine[k]) is int and machine[k] >= 0 for k in ("threads", "word", "optimization"))
                and machine["threads"] > 0 and machine["word"] in (32, 64), "Missing origin evaluation environment")
        self.group, self.machine = group, machine
        self.probes = set()
        self.eligible = group is not None and group not in self.groups
        self.number = 1 + len(self.groups)//5

    def forecast(self, refs, owners, self_read, cold):
        retained = sum(n > 0 for n in owners)
        shape = dict(inputs=len(refs), retained=retained, maintenance=len(refs)-retained,
                     self=self_read, cold=cold)
        key = f"{canonical(self.machine)}/{len(refs)}/{retained}/{int(self_read)}/{int(cold)}"
        prior = self.closed.get(key, {})
        n, direction = prior.get("windows", 0), prior.get("direction", "unknown")
        status = ("no_prior" if not retained else "dependent_group" if not self.eligible else
                  "need_windows" if n < 2 else "unstable" if direction == "mixed" else "stable")
        path = "base" if not retained or (status == "stable" and direction == "base") else "reuse"
        probe = ("no_earlier_read" if not retained else "dependent_group" if not self.eligible else
                 "already_measured" if key in self.pending or key in self.probes else "measure")
        if probe == "measure":
            self.probes.add(key)
        old = dict(key=key, shape=shape, status=status, windows=n, direction=direction,
                   path=path, probe=probe, last=prior.get("window"))
        return forecast(old, prior, self.number) if self.version == 3 else old

    @staticmethod
    def prices(call):
        other = call["comparison"]

        def measure(field):
            common = call["monitor"][field] + call["maintenance"][field]
            active = common + call["active"][field] + call["selection"][field]
            shadow = common + other["passive"][field] + other["passive_lookup"][field]
            return (active, shadow) if call["active"]["frozen"]["path"] == "base" else (shadow, active)

        return (*measure("elapsed_ns"), *measure("allocated"))

    def finish(self, calls, reported):
        group = defaultdict(list)
        if self.eligible:
            for call in calls:
                if call["comparison"]["status"] == "same_witness":
                    group[call["estimate"]["key"]].append(self.prices(call))
        end = self.eligible and (len(self.groups)+1) % 5 == 0
        additions = {}
        for key, pairs in group.items():
            prices = list(zip(*pairs, strict=True))
            additions[key] = (twice_median(y-x for x, y, *_ in pairs), len(pairs), *map(max, prices))
        updates = {}
        if end:
            for key in sorted(self.pending.keys() | additions.keys()):
                rows = list(self.pending.get(key, ()))
                if key in additions:
                    rows.append(additions[key])
                diff, counts, base, reuse, base_memory, reuse_memory = zip(*rows, strict=True)
                delta = twice_median(diff)
                local = "base" if delta > 0 else "reuse" if delta < 0 else "mixed"
                earlier = self.closed.get(key, {})
                updates[key] = dict(key=key, window=self.number, windows=earlier.get("windows", 0)+1,
                                    direction=local if earlier.get("direction", local) == local else "mixed",
                                    local_direction=local, median_delta_fourfold_ns=delta,
                                    groups=len(rows), calls=sum(counts), scope="completed_pairs",
                                    base_max_ns=max(base), reuse_max_ns=max(reuse),
                                    base_max_bytes=max(base_memory), reuse_max_bytes=max(reuse_memory))
                if self.version == 3:
                    updates[key]["period"] = period(self.number, rows, earlier)
        expected = dict(machine=self.machine, eligible=self.eligible, window=self.number, closed=list(updates.values()))
        if self.version == 3:
            expected["graded"] = [grade(c, self.prices(c)) for c in calls if c["comparison"]["status"] == "same_witness"]
        require(canonical(reported) == canonical(expected),
                "A price window gained an alias or changed a measured pair")
        if self.eligible:
            self.groups.add(self.group)
            if end:
                self.pending.clear()
                self.closed.update(updates)
            else:
                for key, row in additions.items():
                    self.pending[key].append(row)

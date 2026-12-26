"""Apply pre-certified control descent to real public windows. No suffix search at runtime."""

from collections import Counter
from hashlib import sha256

import numpy as np

from tests.bench.v21_competing_forecast import observed, span
from tests.bench.v21_competing_policy import occupancy
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_quotient_model import feature
from tests.bench.v21_unseen_protocol import require


def witnesses(groups, excluded, before, after, measured, expected):
    """A role outside the calibrated domain is evidence only after it really moves.

    Require a unique, non-overlapping translated footprint for each reverse
    colour exchange. Reject collisions rather than assigning unseen identities.
    """
    height, width = before.shape
    used = set()
    new = []
    for source, actual, nominal in zip(groups, measured, expected, strict=True):
        if actual == nominal:
            continue
        x0, y0 = source[0]
        offsets = [(x-x0, y-y0) for x, y in source]
        choices = []
        for row, col in np.argwhere((before == actual) & (after == nominal)):
            mask = [(int(col)+dx, int(row)+dy) for dx, dy in offsets]
            if all(0 <= x < width and 0 <= y < height and (x, y) not in excluded
                   and before[y, x] == actual and after[y, x] == nominal for x, y in mask):
                choices.append(mask)
                if len(choices) > 1:
                    return None
        if not choices or used.intersection(choices[0]):
            return None
        used.update(choices[0])
        new.append(choices[0])
    return new or None


def descend(node, certificate, values, pose):
    """The quotient determines the control. The finer row supplies the nominal forecast."""
    keep = certificate["minimal"][0]
    query = feature(pose, values, keep)
    guard = feature(pose, values, certificate["varied"])
    classes = set()
    rows = []
    for j, branch in enumerate(node["children"]):
        predicted = branch["reading"]
        if feature(predicted["occupied"], predicted["values"], keep) == query:
            classes.add(certificate["classes"][j])
        if feature(predicted["occupied"], predicted["values"], certificate["varied"]) == guard:
            rows.append(j)
    if len(classes) != 1 or len(rows) != 1:
        return None
    row = rows[0]
    label = certificate["factor"][classes.pop()-1]
    if certificate["labels"][row] != label:
        return None
    return row, certificate["labels"].index(label)


class Guard:
    """The SDK advances this iterator only after comparing the menu, state and level."""

    def __init__(self, packet, certificates, initial, report=None):
        self.report = report
        self.row = None
        self.packet = packet
        self.nodes = certificates
        self.model = packet["question"]
        self.color = self.model["color"]
        self.positions = {tuple(p) for g in packet["members"] for p in g}
        self.excluded = self.positions | {tuple(p) for ref in self.model["refs"] for p in ref["pixels"]}
        self.start = np.asarray(initial, dtype=np.uint8).copy()
        require(list(self.start.shape) == packet["extent"] and
                sha256(self.start.tobytes()).hexdigest() == packet["reference"], "changed observation")
        self.outside = np.ones(self.start.shape, dtype=bool)
        for x, y in self.positions:
            self.outside[y, x] = False
        self.ambient = self.start[self.outside] == self.color
        self.last = self.start
        self.previous = observed(packet, self.start)
        require(self.previous is not None and list(occupancy(self.previous, self.color)) == self.model["start"],
                "invalid initial reference")
        self.images = None
        self.extra = []
        self.inventory = None
        self.executed = []
        self.finish = "boundary"

    def __len__(self):
        return span(self.packet["selected"])

    def __getitem__(self, i):
        return self.executed[i]

    def observe(self, frames):
        self.images = np.asarray(frames).copy()

    def read(self, frame):
        values = observed(self.packet, frame)
        if values is None or not np.array_equal(frame[self.outside] == self.color, self.ambient):
            return None
        if self.extra:
            colors = []
            for mask in self.extra:
                distinct = {int(frame[y, x]) for x, y in mask}
                if len(distinct) != 1:
                    return None
                colors.append(distinct.pop())
            if Counter(values+colors) != self.inventory:
                return None
        return values

    def select(self, node):
        proof = self.nodes[stamp(node)]
        values = self.read(self.images[-1])
        if values is None:
            return None
        pose = occupancy(values, self.color)
        for image in self.images[:-1]:
            check = self.read(image)
            if check is None or occupancy(check, self.color) != pose:
                return None
        address = descend(node, proof, values, pose)
        if address is None:
            return None
        index, representative = address
        self.row = index+1
        row = node["children"][index]
        expected = row["reading"]["values"]
        if values != expected:
            live = proof["required"][index]
            if (live is None or row["next"]["kind"] != "tail" or not row["next"]["keys"]
                    or len(self.images) != 1 or any(values[i-1] != expected[i-1] for i in live)):
                return None
            extra = witnesses(self.packet["members"], self.excluded, self.last, self.images[-1], values, expected)
            if not extra:
                return None
            self.extra = extra
            self.inventory = Counter(self.previous+[int(self.last[g[0][1], g[0][0]]) for g in extra])
            if self.read(self.images[-1]) is None:
                return None
        self.last, self.previous = self.images[-1], values
        return node["children"][representative]["next"]

    def send(self, key):
        self.images = None
        self.executed.append(self.packet["bindings"][key-1])
        yield self.executed[-1]
        require(self.images is not None and self.images.size, "missing real receipt")

    def mark(self, decision):
        if self.report is not None:
            self.report(step=len(self.executed), decision=decision, row=self.row, extensions=self.extra)

    def __iter__(self):
        require(not self.executed, "iterator reused")
        node = self.packet["selected"]
        while node["kind"] == "read":
            yield from self.send(node["key"])
            self.row = None
            node = self.select(node)
            if node is None:
                self.finish = "read_stop"
                self.mark(self.finish)
                return
            self.mark("no_suffix" if node["kind"] == "unresolved" else "projected" if self.extra else "matched")
            self.row = None
        if node["kind"] != "tail":
            self.finish = "no_suffix"
            return
        for key, predicted in zip(node["keys"], node["occupied"], strict=True):
            yield from self.send(key)
            for frame in self.images:
                values = self.read(frame)
                if values is None or list(occupancy(values, self.color)) != predicted:
                    self.finish = "trajectory_stop"
                    self.mark(self.finish)
                    return
            self.mark("trajectory")
        self.finish = "completed"

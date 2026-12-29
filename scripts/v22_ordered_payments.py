"""Independent post-settlement measurement of ordered, previously unasked reads.

The first verifier constructs the options again. This pass instead checks their
domain, expands the words directly and measures the gap in the remaining
explicit declarations after removing the new service.
"""
from collections import Counter, defaultdict
from hashlib import sha256

import numpy as np

from scripts.v22_operational import digest, require


def visible(frame):
    array = np.asarray(frame)
    require(array.ndim == 2 and array.size and array.dtype.kind in "iu" and
            array.min() >= 0 and array.max() <= 255, "invalid phase frame")
    return np.asarray(array, dtype=np.uint8)


def stamp(frames):
    code = sha256()
    for frame in frames:
        code.update(frame.tobytes())
    return code.hexdigest()


def declared(issue, width, length):
    # Endpoint rows and phase rows are two encodings for a paid site. Count
    # a shared site only once even if multiple readers supplied it.
    claims = set()
    for row in issue["rows"]:
        if row["status"] == "known":
            for site in row["sites"]:
                claims.add((length, site))
    for row in issue["phases"]:
        for x, y in row["members"]:
            require(type(x) is type(y) is int and 0 <= x < width and y >= 0, "invalid declared phase port")
            claims.add((row["phase"], y*width+x+1))
    return claims


def expand(option, frame):
    length = option["phases"]
    require(type(length) is int and length > 1 and option["words"], "empty ordered declaration")
    cells = frame.ravel().copy()
    changes = defaultdict(list)
    first = None
    last_site = returning = 0
    for site, word in option["words"]:
        require(type(site) is int and last_site < site <= cells.size and word, "invalid phase member")
        last_site = site
        start = current = int(cells[site-1])
        last = 0
        for phase, old, new in word:
            require(all(type(v) is int for v in (phase, old, new)) and last < phase <= length
                    and old == current != new and 0 <= new <= 255, "disconnected phase edit")
            changes[phase].append((site, new))
            last, current = phase, new
        if current == start:
            returning += 1
            if first is None:
                first = dict(site=site, start=start, phase=word[0][0], value=word[0][2], end=current)
    return cells, changes, first, returning


def measure(option, issue, frame, replies):
    cells, changes, first, returning = expand(option, frame)
    phases = option["phases"]
    old = declared(issue, frame.shape[1], phases)
    added = sum((phase, site) not in old for phase, edits in changes.items() for site, _ in edits)
    require(type(option["added"]) is int and added == option["added"], "changed phase coverage")
    expected = sha256()
    mismatch = None
    per_phase = defaultdict(list)
    predictions = {}
    for k, site in old:
        require(type(site) is type(k) is int and 1 <= site <= cells.size and k >= 1, "phase site outside the frame")
        per_phase[k].append(site)
    for phase in range(1, phases+1):
        for site, color in changes.get(phase, ()):
            cells[site-1] = color
        expected.update(cells.tobytes())
        for site in per_phase.get(phase, ()):
            predictions[phase, site] = int(cells[site-1])
        if replies is not None and mismatch is None and phase <= len(replies):
            actual = replies[phase-1].ravel()
            different = np.flatnonzero(cells != actual)
            if different.size:
                i = int(different[0])
                mismatch = dict(phase=phase, site=i+1, expected=int(cells[i]), actual=int(actual[i]))
    # Keep each reader's first contradiction, including an absent phase.
    collisions = []
    for row in issue["rows"] + issue["phases"]:
        if row.get("status", "known") != "known":
            continue
        k = row.get("phase", phases)
        sites = row["sites"] if "phase" not in row else (y*frame.shape[1]+x+1 for x, y in row["members"])
        for site in sites:
            value = predictions.get((k, site))
            if row["value"] != value:
                collisions.append(dict(id=row["id"], phase=k, site=site, legacy=row["value"], expected=value))
                break
    require(digest(option["conflicts"]) == digest(collisions), "different legacy disagreement")
    if replies is not None and mismatch is None and len(replies) != phases:
        mismatch = dict(phase=1+min(phases, len(replies)), site=0, expected=phases, actual=len(replies))
    edits = sum(map(len, changes.values()))
    return dict(path=expected.hexdigest(), first_return=first, mismatch=mismatch,
                members=len(option["words"]), returning_members=returning, edits=edits,
                additional_edits=added, covered_edits=edits-added, phases=phases, frame_positions=cells.size*phases)


def check_sources(option, path, records, cmd, image):
    proof = option["proof"]
    require(proof and len(proof) == len(set(proof)) and set(proof) <= records.keys(),
            "missing or repeated phase proof")
    pool = {ref: item for ref, item in records.items() if item[0] == image}
    require(not any(item[1] == tuple(cmd) for item in pool.values()), "repeated regional command")
    support = {ref: item[1] for ref, item in pool.items() if item[2] == path}
    require(len(support) >= 2 and set(proof) <= support.keys(), "transplanted phase evidence")
    xs, ys = zip(*(action[1:] for action in support.values()), strict=True)
    left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
    bounds = [left, top, right, bottom]
    require(digest(option["bounds"]) == digest(bounds) and left <= cmd[1] <= right and top <= cmd[2] <= bottom,
            "different regional extent")
    for ref, (_, (_, x, y), _, _) in pool.items():
        require(ref in support or not (left <= x <= right and top <= y <= bottom), "contradictory phase history")
    kind = "product"
    for axis, coordinates in enumerate((xs, ys), 1):
        witness = [support[ref][axis] for ref in proof]
        if cmd[axis] in coordinates:
            require(cmd[axis] in witness, "lost a measured coordinate")
        else:
            require(min(witness) < cmd[axis] < max(witness), "missing interpolation bound")
            kind = "interval"
    require(kind == option["kind"], "changed coordinate construction")


class OrderedPayments:
    def __init__(self):
        self.history = {}
        self.cases = []
        self.totals = Counter()
        self.last = 0

    def observe(self, row, decision, check, previous, data):
        step, event, cmd = row["step"], row["event"], row["action"]
        require(step > self.last, "phase payment order changed")
        issue = decision.get("generated_reads") or {}
        paid = check.get("generated_reads") or {}
        audit = row.get("generated_reads") or {}
        found = ["region" in payload for payload in (issue, paid, audit)]
        require(all(found) or not any(found), "missing ordered payment")
        continuous = row["boundary"] in ("continuous", "isolated_probe")
        if not any(found) and (not continuous or cmd[0] != 6):
            if not continuous:
                self.history.clear()
            self.last = step
            return
        frame = visible(previous["frame"][-1])
        image = sha256(frame.tobytes(order="F")).hexdigest()
        replies = [visible(f) for f in data["frame"]] if continuous else None
        require(len(cmd) == 3 and all(type(v) is int for v in cmd) and cmd[0] == 6 and
                0 <= cmd[1] < frame.shape[1] and 0 <= cmd[2] < frame.shape[0], "invalid regional command")
        if continuous:
            require(event not in self.history, "replayed phase event")
            require(replies and all(r.shape == frame.shape for r in replies), "different reply extent")
        if all(found):
            require(row["boundary"] != "isolated_probe" and
                    issue["before"] == row["before"] and issue["command"] == cmd and
                    issue["extent"] == list(frame.shape) and issue["image"] == image and paid["event"] == event and
                    paid["source"] == audit["seal"] == issue["seal"] ==
                    digest({k: v for k, v in issue.items() if k != "seal"}), "detached phase settlement")
            claim = issue["region"]
            require(claim["control"] is False and type(claim["version"]) is int and claim["version"] == 1
                    and claim["options"] and claim["id"] == "generated-read/phase/" + digest([
                        issue["before"], cmd, issue["extent"], image, {k: v for k, v in claim.items() if k != "id"}]),
                    "unbound phase declaration")
            require(digest(audit["region"]) == digest(dict(issue=claim, settlement=paid["region"])),
                    "misreported phase use")
            self._verify(step, event, issue, paid, frame, replies)
        if continuous:
            self.history[event] = (image, tuple(cmd), stamp(replies), len(replies))
        else:
            self.history.clear()
        self.last = step

    def _verify(self, step, event, issue, paid, frame, replies):
        claim = issue["region"]
        reads = issue["reads"]
        require(reads and reads[-1] == issue["before"] and len(set(reads)) == len(reads), "invalid phase prefix")
        records = {ref: self.history[ref] for ref in reads[1:] if ref in self.history}
        options = claim["options"]
        issued = len(options) == 1 and not options[0]["conflicts"]
        require(claim["status"] == ("issued" if issued else "disputed") and
                (paid["status"] == "settled") == (replies is not None), "invalid regional eligibility")
        outcomes, outcomes_seen = [], set()
        for option in options:
            proof = option["proof"]
            require(proof and all(ref in records and records[ref][3] == option["phases"] for ref in proof),
                    "unobserved phase count")
            row = measure(option, issue, frame, replies)
            require(row["path"] not in outcomes_seen, "duplicated phase path")
            outcomes_seen.add(row["path"])
            check_sources(option, row["path"], records, issue["command"], issue["image"])
            if replies is not None:
                outcomes.append(dict(complete=row["mismatch"] is None, mismatch=row["mismatch"]))
        status = "unknown" if replies is None else "disputed" if not issued else (
            "supported" if outcomes[0]["complete"] else "refuted")
        require(digest(paid["region"]) == digest(dict(id=claim["id"], status=status, outcomes=outcomes)),
                "unpaid or changed phase result")
        counts = Counter({status: 1, "unseen_commands": 1, "alternatives": len(options)})
        first = None
        if status == "supported":
            first = row.pop("first_return")
            for name in ("path", "mismatch"):
                del row[name]
            counts.update(row)
            counts[options[0]["kind"]] += 1
        self.totals.update(counts)
        self.cases.append(dict(step=step, event=event, before=issue["before"], claim=claim["id"],
                               command=issue["command"], status=status, first_return=first, counts=dict(counts),
                               sources=[o["proof"] for o in options], outcomes=outcomes))

    def report(self):
        return dict(counts=dict(self.totals), cases=self.cases, control=False,
                    scope="explicit_endpoint_and_phase_declarations_at_the_same_complete_command")

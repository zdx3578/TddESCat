"""Replay the paid domain and key obligations of a membership transaction."""
from collections import Counter
import json

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v21_join_replay import source_table

FIELDS = ("inclusions", "domain_rows", "key_rows", "rechecks", "open")
CHARGES = ("screen_ns", "activation_ns", "comparison_ns", "settlement_ns", "profile_screen_ns", "component_issue_ns")


def paid_charge(counts):
    # Each pair already charges the nested view, validation and interpreter.
    return sum(counts.get(key, 0) for key in CHARGES)


class ComponentKeyAudit:
    def __init__(self, session, public, revision):
        version = session.get("component_key_version", 0)
        require(type(version) is int and (version == 0 or version == 1 and revision == 1 and not session.get("frozen")),
                "Invalid component protocol")
        self.enabled = version == 1
        self.public = public
        self.checked = {}

    def verify_binding(self, source):
        scope = source["scope"]
        names = source["rights"]
        require(isinstance(names, list) and len(set(names)) == len(names)
                and len(scope) == 5 and scope[:3] == ["visible-frame", source["event"], "components-exact"]
                and scope[3].startswith("color-support-") and scope[4] == "before",
                "Different producer, scope or frame")
        choices = [d for d in (4, 8) if {f"adjacent-{d}", f"color-{d}"} <= set(names)]
        require(choices, "Missing authority over a complete pair of source tables")
        if self.public is None or len(choices) != 1:
            return False
        d, = choices
        key = tuple(scope), d
        if key not in self.checked:
            if len(self.checked) >= 64:
                self.checked.pop(next(iter(self.checked)))
            event = json.loads((self.public / "events" / (scope[1]+".json")).read_bytes())
            require(event["event_id"] == scope[1] and event["completion"] == "confirmed", "Wrong receipt for inclusion")
            frame = public_response(self.public, event)["frame"][-1]
            try:
                who, edges, colors = source_table(frame, scope, d)
            except ValueError:
                # Some unions of components cannot be reconstructed from the
                # support identifier. Preserve these as unverified.
                self.checked[key] = None
            else:
                roles = {r for r, _ in colors[0]}
                require(all(u in roles and v in roles for u, v in edges[0]), "Public endpoint outside count domain")
                self.checked[key] = who
        if self.checked[key] is None:
            return False
        require(self.checked[key] == source["target"], "Count rebound to another subject")
        return True

    def check(self, record, pairs):
        counts = Counter(record["counters"])
        actual, extra = Counter(), Counter()
        charges = {k: v for k, v in counts.items() if k.startswith("component_")}
        grants = [use for use in record["uses"] if "component" in use]
        if not self.enabled:
            require(not grants and not charges and all("inclusions" not in
                    (((p["pull"].get("work") or {}).get("handler") or {}).get("counts") or {}) for p in pairs),
                    "Component proof in a legacy transaction")
            return extra
        require(all(type(v) is int and v >= 0 for v in charges.values())
                and bool(counts["component_issued"]+counts["component_no_epoch"]) == ("component_issue_ns" in charges),
                "Uncharged issue of component evidence")

        def observe(prefix, source, paid):
            if paid is None:
                return
            require(isinstance(paid, dict) and set(FIELDS[1:]) <= paid.keys()
                    and all(type(v) is int and v >= 0 for v in paid.values()), "Missing count work")
            actual[prefix+"calls"] += 1
            for field in FIELDS:
                actual[prefix+field] += paid.get(field, 0)
            if paid.get("inclusions", 0):
                state = "rebound" if self.verify_binding(source) else "unverified"
                extra[prefix+state] += paid["inclusions"]

        ordinals = []
        for use in grants:
            grant = use["component"]
            require(use["route"] == "demand" and use["choice"] == "demand" and use["approval"]
                    and type(grant["ordinal"]) is int and isinstance(grant["counts"], dict),
                    "Unlicensed component delivery")
            ordinals.append(grant["ordinal"])
            observe("component_served_", dict(use, rights=grant["rights"]), grant["counts"])
        require(sorted(ordinals) == list(range(1, len(grants)+1)) and len(grants) <= counts["route_demand"],
                "Duplicated or missing component delivery")
        for entry in pairs:
            work = entry["pull"]["work"]["handler"]
            observe("component_trial_", entry["input"], work.get("counts"))
        observed = Counter({k: v for k, v in charges.items()
                            if k not in ("component_issue_ns", "component_issued", "component_no_epoch")})
        require(observed == actual, "Inconsistent paid component operations")
        return extra

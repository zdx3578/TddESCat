"""Reconstruct the exact legal, offered, ranked and paid public commands.

Use bit sets for the public parameter domain. Do not enumerate a product of
components and commands. A scope without an object reader stays visible.
"""

from collections import Counter
from hashlib import sha256

from scripts.v21_dispatch_inventory import command
from scripts.v21_scoped_claims import digest
from tests.bench.public_coverage import parameter_key


STAGES = ("legal", "offered", "ready", "ranked", "paid")
IDS = range(1, 8)
CLICKS = (1 << 4096) - 1


def require(condition, message):
    if not condition:
        raise ValueError("Command domain " + message)


def address(action):
    i, x, y = command(action)
    return i, 1 << (64*y+x) if i == 6 else 1


def masks(prior, decision, opportunities):
    arb = decision["task_arbitration"]
    menu = prior["available_actions"]
    require(menu and len(menu) == len(set(menu)) and all(type(i) is int and i in IDS for i in menu),
            "changed the public menu")
    sets = {i: [CLICKS if i == 6 else 1, 0, 0, 0, 0] for i in menu}
    ranked = set(arb.get("ranking_ready", arb["ready"]))
    require(arb["choice"] in arb["candidates"] and arb["choice"]["ready"]
            and ranked <= {p["question"] for p in arb["candidates"] if p["ready"]},
            "missing winner or rank candidate")
    outside = 0
    for item in arb["candidates"]:
        i, bit = address(item["action"])
        if i not in sets:
            require(not (item["ready"] and item["question"] in ranked), "ranked an unavailable action")
            outside += 1
            continue
        sets[i][1] |= bit
        if item["ready"]:
            sets[i][2] |= bit
            if item["question"] in ranked:
                sets[i][3] |= bit
    i, bit = address(decision["action"])
    require(i in sets and arb["choice"]["action"] == decision["action"]
            and arb["choice"]["question"] in ranked and sets[i][3] & bit, "paid an unranked command")
    sets[i][4] = bit
    expected = [dict(id=k, legal=row[0].bit_count(), offered=row[1].bit_count(), ready=row[2].bit_count(),
                     selected=row[4].bit_count()) for k, row in sorted(sets.items())]
    require(opportunities["actions"] == expected and opportunities["commands"] == sum(r["legal"] for r in expected),
            "counts disagree with the exact command sets")
    return sets, outside


def packed(value):
    """Keep the shorter of a sparse index and a hexadecimal bit set."""
    if not value:
        return []
    mask = format(value, "x")
    if value.bit_count()*5 >= len(mask):
        return mask
    result = []
    while value:
        least = value & -value
        result.append(least.bit_length()-1)
        value ^= least
    return result


def projection(sets):
    """Store a disjoint partition. The complement within the menu was never offered."""
    return {str(i): [packed(r[j] & ~r[j+1]) for j in (1, 2, 3)] + [packed(r[4])]
            for i, r in sorted(sets.items())}


def read_frame(prior):
    frame = prior["frame"][-1]
    require(frame and frame[0] and all(len(row) == len(frame[0]) for row in frame), "ambiguous canvas")
    key = sha256()
    for row in frame:
        key.update(bytes(row))
    return digest([prior["game_id"], prior["guid"], prior["levels_completed"], prior["state"],
                   sorted(prior["available_actions"]), len(frame), len(frame[0]), key.hexdigest()])


def click_read(decision, event, prior, check, grid, offered):
    domain = decision.get("click_binding_domain")
    actual = event["action"]["id"] == 6
    if not domain:
        require(6 not in prior["available_actions"] or not actual, "paid click without a public partition")
        return dict(kind=None)
    visible = prior["frame"][-1]
    require(6 in prior["available_actions"] and domain["before"] == event["before_ref"]
            and domain["extent"] == [len(visible), len(visible[0])]
            and set(domain["counts"]) == {"object", "ambiguous", "background", "unread"}
            and all(type(n) is int and n >= 0 for n in domain["counts"].values())
            and sum(domain["counts"].values()) == 4096, "incomplete public coordinate partition")
    require(grid and grid["before"] == domain["before"] and grid["point_count"] == offered
            and sum(grid["counts"].values()) == offered and set(grid["counts"]) == set(domain["counts"])
            and all(0 <= n <= domain["counts"][kind] for kind, n in grid["counts"].items())
            and grid["evidence"] in ("frozen", "reconstructed"), "missing public candidate coordinates")
    result = dict(kind=None, counts=domain["counts"], offered=grid["counts"], partition=domain["partition"])
    if actual:
        from scripts.v19_action_coverage import click_evidence
        trace = check["click_binding"]
        require(domain["selected"] == trace["selected"] and domain["partition"] == trace["partition"],
                "selected another screen support after dispatch")
        read = click_evidence(trace, event, grid)
        result.update(kind=read["kind"], screen=read["screen"], component=read["component"],
                      phases=read["phases"], evidence=grid["evidence"], inverse_verified=read["grid_to_screen"] is not None)
    return result


def primary_control(decision, check, controls, ranking):
    arb = decision["task_arbitration"]
    winner = arb["choice"]["question"]
    grants, independent, withdrawals, offers = set(), set(), set(), set()
    for answer in check.get("control_qualifications", ()):
        if answer.get("admitted"):
            grant = answer["admitted"]
            require(answer["group"] and answer["source_outside"] and not answer["scope_conflict"]
                    and grant["event"] == check["event_ref"] and grant["group"] == answer["group"]
                    and answer["status"] == "supported", "admitted an unsupported permission")
            grants.add(grant["id"])
            if controls[answer["question"]]["verified"]:
                independent.add(grant["id"])
        if answer.get("withdrawal"):
            withdrawals.add(answer["withdrawal"]["grant"])
    for candidate in arb["candidates"]:
        offer = candidate.get("control_use") or {}
        if offer.get("grant") and offer.get("mode") == "adopt":
            offers.add((candidate["question"], offer["grant"], offer["scope"], parameter_key(candidate["action"])))
    # The ranking verifier independently binds the earlier grant, proof and
    # readiness. A proposal by itself is not a verified re-encounter.
    qualified = set()
    if ranking is not None:
        require(ranking["event"] == check["event_ref"] and ranking["before"] == decision["before_ref"],
                "stale control ranking")
        for entry in ranking["available"]:
            key = (entry["question"], entry["grant"], entry["scope"], parameter_key(entry["action"]))
            require(key in offers, "unknown qualified service")
            qualified.add(key)
    issued = [c["control_use"] for c in decision["question_contracts"] if c.get("control_use")]
    primary = [u for u in issued if u["participation"] == "dispatch"]
    result = dict(grants=sorted(grants), verified_grants=sorted(independent), revoked=sorted(withdrawals),
                  offers=sorted(offers), encounters=sorted(qualified), shared=len(issued)-len(primary),
                  withheld=sorted({r["grant"]["id"] for r in decision.get("withheld_motions", ())}), status="none")
    if not primary:
        return result
    use, = primary
    require(use["question"] == winner and use["before_ref"] == decision["before_ref"]
            and use["definition"]["action"] == decision["action"], "primary control detached from the winner")
    record = controls.get(winner)
    result.update(scope=use["scope"], reader=winner, status="validation" if not use["grant"] else "adoption",
                  verified=bool(record and record["verified"]))
    if record:
        paid = record["receipt"]
        require(paid["question"] == winner and paid["event"] == check["event_ref"]
                and paid["scope"] == use["scope"] and paid["grant"] == use["grant"]
                and paid["participation"] == "dispatch", "paid another promise")
        result.update(outcome=paid["status"], group=paid["group"], outside=paid["source_outside"],
                      conflict=paid["scope_conflict"], withdrawn=bool(paid["withdrawal"]))
    if use["grant"]:
        grant = use["grant"]["id"]
        key = (winner, grant, use["scope"], parameter_key(decision["action"]))
        require(key in offers, "unoffered permission counted as adopted")
        result["adopted"] = grant
        result["qualified"] = key in qualified
        service = check["scoped_settlement"]
        from scripts.v21_goal_settlements import service_scope
        scope = service_scope(winner, use["scope"])
        matching = [f for f in service["facts"] if f["reader"] == winner and f["scope"] == scope
                    and f["purpose"] == "control"]
        if decision.get("scoped_use_version", 0) >= 3:
            fact, = matching
            require(fact["event"] == check["event_ref"], "future control result")
            result.update(fact=fact["id"], settlement=fact["outcome"], eligible=fact["eligible"])
    return result


def assess_pair(prior, now):
    origins = prior["group"], now["group"]
    prior_groups = prior["before_group"], now["before_group"]
    if None in origins + prior_groups:
        source = "unknown"
    elif len(set(origins + prior_groups)) != 4:
        source = "overlap"
    else:
        source = "four_groups"
    return dict(first=prior["event"], second=now["event"], source=source,
                same_previous=prior["previous"] == now["previous"],
                change="none" if prior["action"] == now["action"] else
                       "parameter" if prior["action"][0] == now["action"][0] else "action",
                different_response=prior["response"] != now["response"],
                same_phase_count=prior["phases"] == now["phases"],
                clock_excluded=False, cause="unverified")


def group_bounds(rows):
    """Finite observed range. Repeated evidence is not another Bernoulli trial."""
    groups = {}
    unknown = 0
    for row in rows:
        c = row["control"]
        if c["status"] != "adoption":
            continue
        if not row["group"]:
            unknown += 1
            continue
        key = c["scope"], row["group"]
        outcomes = groups.setdefault(key, set())
        if (c["verified"] and c["qualified"] and c.get("outside") and c.get("eligible") and not c.get("conflict")
                and c.get("group") == row["group"]):
            outcomes.add(c["settlement"])
        else:
            outcomes.add("unknown")
    supported = sum(v == {"supported"} for v in groups.values())
    refuted = sum("refuted" in v for v in groups.values())
    n = len(groups)
    return dict(scope_groups=n, ungrouped_receipts=unknown, supported=supported, refuted=refuted,
                unresolved=n-supported-refuted, observed_range=[supported/n, 1-refuted/n] if n else None,
                independent_sampling=False)


def summarize(rows):
    totals = {}
    for i in IDS:
        eligible = [r for r in rows if i in r["masks"]]
        paid = [r for r in eligible if r["action"][0] == i]
        counts = Counter()
        unions = [0] * len(STAGES)
        for r in eligible:
            for j, mask in enumerate(r["masks"][i]):
                counts[STAGES[j]] += mask.bit_count()
                unions[j] |= mask
        totals[str(i)] = dict(
            menus=len(eligible), status="paid" if paid else "not_selected" if eligible else "no_opportunity",
            occurrences={s: counts[s] for s in STAGES}, distinct={s: v.bit_count() for s, v in zip(STAGES, unions)},
            gaps={s: counts[s]-counts[t] for s, t in zip(STAGES, STAGES[1:])},
            groups=len({r["group"] for r in paid if r["group"]}), ungrouped=sum(not r["group"] for r in paid),
            readable=sum(bool(r["response"]) for r in paid), no_stability_reader=sum(not r["readers"] for r in paid),
            visible_components=sum(r["components"] for r in paid),
            without_motion_reader=sum(r["without_reader"] for r in paid),
            controlled=sum(r["control"]["status"] == "adoption" for r in paid),
            validations=sum(r["control"]["status"] == "validation" for r in paid),
            grants=sum(len(r["control"]["grants"]) for r in paid),
            verified_grants=sum(len(r["control"]["verified_grants"]) for r in paid),
            revoked=sum(len(r["control"]["revoked"]) for r in paid),
            offered_grants=sum(len({grant for _, grant, _, key in r["control"]["offers"] if key[0] == i})
                               for r in eligible),
            qualified_encounters=sum(len({grant for _, grant, _, key in r["control"]["encounters"] if key[0] == i})
                                     for r in eligible),
            qualified_adoptions=sum(bool(r["control"].get("qualified")) for r in paid),
            shared_services=sum(r["control"]["shared"] for r in paid),
            control_groups=group_bounds(paid), minimal_cause="unverified" if paid else "no_paid_opportunity")
        if i == 6:
            result = totals["6"]
            result["selected_kind"] = dict(Counter(r["click"]["kind"] for r in paid))
            for source, target in (("counts", "coordinate_classes"), ("offered", "offered_classes")):
                result[target] = {k: sum(r["click"].get(source, {}).get(k, 0) for r in eligible)
                                  for k in ("object", "ambiguous", "background", "unread")}
            result["missing_partition"] = sum("counts" not in r["click"] for r in eligible)
            result["untried_legal"] = packed(unions[0] & ~unions[-1])
    return totals


class CommandDomains:
    """Accumulate only checked opportunities from real, paid commands."""

    def __init__(self):
        self.rows = []
        self.seen = set()
        self.previous = None
        self.frontier = {}
        self.contrasts = []
        self.repeats = []

    def observe(self, decision, check, event, prior, opportunities, groups, controls, grid, ranking=None):
        ref = event["event_id"]
        source = event["before_ref"]
        require(opportunities and ref not in self.seen and event["completion"] == "confirmed"
                and check["event_ref"] == ref
                and opportunities["before_ref"] == source == decision["before_ref"]
                and decision["action"] == event["action"] and decision["command_id"] == event["command_ref"],
                "contains a duplicate, unpaid, or displaced command")
        sets, outside = masks(prior, decision, opportunities)
        unit = check["action_object_unit"]
        phases = unit["phases"]
        require(unit["source"]["event"] == ref and unit["source"]["before"] == source
                and unit["source"]["action"] == event["action"] and len(phases) == event["frame_count"]
                and list(range(len(phases))) == [p["phase"] for p in phases], "lost source, phase, or receipt")
        isolated = event["action"]["id"] == 7
        require(opportunities["isolated"] is isolated, "changed isolation boundary")
        key = parameter_key(event["action"])
        comparable = (unit["boundary"] == "continuous" and not isolated and phases
                      and all(p["from_before"] is not None for p in phases))
        response = digest([p["from_before"] for p in phases]) if comparable else None
        row = dict(event=ref, before=source, sequence=event["sequence"], action=key,
                   previous=parameter_key(prior["action_input"]), scene=read_frame(prior), masks=sets,
                   components=opportunities["components"], without_reader=opportunities["selected_without_motion_reader"],
                   motion_readers=opportunities["motion_readers"], readers=len(unit.get("stability", {}).get("rows", ())),
                   group=groups.get(ref), before_group=groups.get(source),
                   click=click_read(decision, event, prior, check, grid, sets[6][1].bit_count() if 6 in sets else 0),
                   outside_menu=outside,
                   phases=len(phases), boundary=unit["boundary"], response=response,
                   control=primary_control(decision, check, controls, ranking))
        # A new reset, a broken phase boundary or an isolated action breaks
        # continuity. Keep the two most recent distinct commands per scene.
        require(self.previous != ref and (not self.rows or self.rows[-1]["sequence"] < row["sequence"]),
                "out of order command")
        if self.previous != source or not comparable or row["previous"][0] == 7:
            self.frontier.clear()
        if comparable and row["previous"][0] != 7:
            recent = self.frontier.get(row["scene"], ())
            same = next((r for r in recent if r["action"] == key), None)
            if same:
                self.repeats.append(assess_pair(same, row))
            other = next((r for r in recent if r["action"] != key), None)
            if other:
                self.contrasts.append(assess_pair(other, row))
            self.frontier[row["scene"]] = [row] + ([other] if other else [])
        self.rows.append(row)
        self.previous = ref
        self.seen.add(ref)

    def report(self, total):
        require(len(self.rows) == total, "omitted an ordinary action")
        windows = []
        for ix in range(0, total, 5):
            part = self.rows[ix:ix+5]
            windows.append(dict(first=ix+1, last=ix+len(part), tail=len(part) < 5, domains=summarize(part)))
        domains = summarize(self.rows)
        require(sum(v["occurrences"]["paid"] for v in domains.values()) == total, "double paid an alias")
        rows = [dict({k: v for k, v in row.items() if k != "masks"}, partition=projection(row["masks"]))
                for row in self.rows]
        return dict(version=1, ordinary=total, domains=domains, windows=windows, rows=rows,
                    partition_order=["blocked", "not_ranked", "lost_ranking", "paid"],
                    addressing="bit_64y_plus_x_or_zero_for_nonclick", encoding="hex_or_sparse_indices",
                    comparison="two_recent_distinct_commands_on_exact_visible_scene",
                    contrasts=self.contrasts, repeats=self.repeats)

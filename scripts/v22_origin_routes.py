"""Read-set consumption and prior-removal comparisons on independently audited receipts."""
from collections import Counter
import json

from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import effect_declaration_rows, read_public_file
from scripts.v19_source_capability import check_source_capability
from scripts.v22_health import History, require


def _measure(record, histories, step, width=5):
    """One row per actually executed proof, regardless of the number of consumers."""
    claims = Counter()
    for slot, n in record["runs"]:
        claims[slot] += n
    totals = Counter()
    calls = (record.get("derivations") or {}).get("calls")
    samples = []
    measured = set()
    for slot, (proof, uses) in enumerate(zip(record["proofs"], record["eligibility"], strict=True), 1):
        status = proof["status"]
        totals.update(proofs=1, declarations=claims[slot], eligibility=uses,
                      shared_proofs=int(bool(uses and claims[slot])))
        totals["proofs_"+status] += 1
        totals["eligibility_"+status] += uses
        sample = dict(slot=slot, status=status, declarations=claims[slot], eligibility=uses)
        samples.append(sample)
        if calls is None:
            totals["unobserved"] += 1
            continue
        call = calls[slot-1]
        active = call["active"]
        offered = sum(bool(i) for i in call["prefix"])
        consumed = sum(bool(i) for i in active["by_slot"])
        totals.update(eligible=int(bool(offered)), reused=int(bool(consumed)), offered_refs=offered,
                      reused_refs=consumed, raw=active["frozen"]["raw"], verified=len(active["checked"]))
        contrast = call["comparison"]
        sample.update(path=active["frozen"]["path"], reason=active["frozen"]["reason"],
                      offered=offered, consumed=consumed, comparison=contrast["status"])
        if not offered:
            continue
        # The independent route audit has checked the passive and empty-index
        # arms. A price probe on an unused path earns no reuse credit.
        if contrast["status"] == "same_witness":
            delta = contrast["removed"]["frozen"]["raw"] - active["frozen"]["raw"]
            require(delta == consumed, f"slot {slot} prior-removal change")
            totals.update(compared=1, reused_compared=int(bool(consumed)), measured_reads_saved=delta)
            if consumed:
                # Compare selection + invocation only. A smaller number of raw
                # reads does not imply a lower elapsed time or a better action.
                elapsed = active["elapsed_ns"] + call["selection"]["elapsed_ns"]
                removed = contrast["removed"]["elapsed_ns"] + contrast["removed_lookup"]["elapsed_ns"]
                sample["extra_ns"] = elapsed - removed
                shape = (call["estimate"]["key"] if "estimate" in call else
                         (len(call["prefix"]), offered, record["event"] in proof["reads"], slot == 2))
                # A repeat of an old confirmation or another slot of the same
                # shape on this receipt is not an independent trial.
                if record["group"] == record["event"] and shape not in measured:
                    measured.add(shape)
                    if shape not in histories:
                        histories[shape] = History(width)
                    state = histories[shape].update(step, elapsed <= removed)
                    sample["trend"] = state["trend"]
                    sample["first_slower"] = state["first_failure"]
                    sample["followup_of"] = state["followup_of"]
                    totals.update(timed=1, slower=int(elapsed > removed),
                                  worsening_twice=int(state["trend"] == "worsening_twice"))
        else:
            totals["pending_comparison"] += 1
    return dict(totals), samples


class OriginRouteReview:
    """Only a confirmation group survives the receipt. Slots always start at one."""

    def __init__(self, public, *, width=5):
        self.width = width
        self.public = public
        session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.groups = confirmation_groups(session)
        self.version = session.get("source_capability_version", 0)
        self.routes = session.get("origin_derivations_version", 0)
        self.events = {}
        self.segment = 0
        self.steps = []
        self.counts = Counter()
        self.histories = {}
        self.previous = None

    def check(self, event, decision, check):
        ref = event["event_id"]
        require(ref not in self.events, f"{ref} duplicate source receipt")
        self.events[ref] = dict(action=event["action"])
        if event["action"]["id"] == 0:
            require(decision is None and check is None, f"{ref} source claim during reset")
            self.segment += 1
            self.histories.clear()
            self.previous = ref
            return None
        try:
            require(decision is not None and check is not None, "missing source receipt")
            row = dict(event=ref, step=len(self.steps)+1, segment=self.segment, command=event["command_ref"])
            if self.version:
                require(event["before_ref"] == self.previous and decision["command_id"] == event["command_ref"] and
                        decision["before_ref"] == event["before_ref"] and
                        decision["action"] == event["action"] == check["action"], "unrelated source consumer")
                record_confirmation_group(self.groups, event, decision, check, lambda k: (self.events[k], None))
                # Compressed declarations must be read from the sealed decision.
                # Keep only the two columns used by the existing independent audit.
                claims = [dict(query_ref=q["query_ref"], reads=q["reads"])
                          for q in effect_declaration_rows(self.public, decision)]
                require(len({q["query_ref"] for q in claims}) == len(claims), "duplicate source declaration")
                decision = dict(decision, effect_declarations=claims)
            checked = check_source_capability(self.version, self.groups, ref, decision, check, derivations=self.routes)
            if checked is not None:
                counts, slots = _measure(check["source_independence"], self.histories, row["step"], self.width)
                row.update(counts=counts, slots=slots)
                self.counts.update(counts)
        except (ValueError, KeyError, TypeError, IndexError, AssertionError) as exc:
            raise ValueError(f"{ref} source audit failed: {exc}") from exc
        self.previous = ref
        self.steps.append(row)
        return row

    def finish(self, actions):
        require(len(self.steps) == actions, "missing source receipt")
        return dict(version=self.version, derivations=self.routes, counts=dict(self.counts), steps=self.steps)

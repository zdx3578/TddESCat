"""Distinguish payable history commitments from a queued diagnostic with no legal start."""


def history_blocks(arb):
    if arb.get("window_history_review") or arb.get("history_continuations") or arb.get("history_starts"):
        return True
    wait = arb.get("window_history_wait")
    if not wait:
        return False
    return arb.get("window_history_routing_version") != 3 or wait.get("reason") != "no_history_start"


def checked_release(arb, prior, priority, active, slot, pulse, operator):
    """The service reader reconstructs the pre-expansion set and paid rotation independently."""
    version = arb.get("window_history_routing_version", 1)
    wait = arb.get("window_history_wait")
    if version != 3 or not wait or wait["reason"] != "no_history_start":
        if "history_release" in arb:
            raise ValueError("Experiment claimed a release without a waiting request")
        return
    added = [*slot, *pulse, *operator]
    channel = "slot" if slot else "pulse" if pulse else "operator" if operator else None
    if history_blocks(arb) or not set(added).isdisjoint(prior):
        raise ValueError("Reopening changed an existing protection or re-added a live vote")
    allowed = (arb.get("service_vote_version") == 1 and bool(arb.get("action_comparison_version")) and
               bool(active) and not priority and not arb.get("branch_continuations"))
    expected = dict(request=wait["id"], allowed=allowed, channel=channel, prior=sorted(prior), added=added,
                    selected=arb["choice"]["question"] in added)
    if added and not allowed or arb.get("history_release") != expected:
        raise ValueError("History release changed the eligible votes or the selected question")

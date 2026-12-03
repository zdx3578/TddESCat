"""Quantifiers used by the existing original public acceptance suite."""
from tddesc_tools.run import STATUS_EXIT


def sample_status(passed, details):
    if details.get("failures"):
        return "FAIL"
    if type(passed) is bool:
        return "PASS" if passed else "UNCOVERED"
    if isinstance(passed, str) and passed in STATUS_EXIT:
        return passed
    raise ValueError("Original observer returned an unknown verdict")


def dimensions(evidence, requirements):
    missing = sorted(name for name, present in requirements.items() if not present)
    return not missing, dict(evidence, required=sorted(requirements), missing=missing)


def campaign_gate(identifier, samples, *, invalid=False, blocked=(), pending=()):
    """Every inspected contract must hold; existence witnesses obey the gate's own identity."""
    if invalid:
        return "FAIL"
    states = [sample_status(verdict, details) for _,verdict,details in samples]
    if "FAIL" in states:
        return "FAIL"
    if blocked or "BLOCKED" in states:
        return "BLOCKED"
    if pending or "NOT_RUN" in states or not samples:
        return "NOT_RUN"
    if identifier == "P31":
        for status, (_, _, details) in zip(states,samples):
            if (status == "PASS") != bool(details.get("original_ticket_chains")):
                return "FAIL"
        return "PASS" if "PASS" in states else "UNCOVERED"
    if identifier == "P36":
        for _,_,details in samples:
            required = set(details["required"])
            if required and any(required <= set(p["observed"]) for p in details["programs"]):
                return "PASS"
        return "UNCOVERED"
    distributed = {"P25","P26","P28","P29","P33","P34","P37","P38","P39","P42","I08","I09","I10","I11","I12","I14","compression_preservation_and_cost"}
    if identifier in distributed:
        required = {tuple(sorted(d["required"])) for _,_,d in samples}
        if len(required) != 1 or not next(iter(required)):
            raise ValueError("Required original sub-obligations changed between games")
        names = set(next(iter(required)))
        observed = set()
        for _,_,d in samples:
            missing = set(d["missing"])
            if not missing <= names:
                raise ValueError("Observer declared an unknown missing sub-obligation")
            observed.update(names-missing)
        return "PASS" if observed == names else "UNCOVERED"
    # These observers check internally linked events, queries or programs within a game.
    return "PASS" if "PASS" in states else "UNCOVERED"


def campaign_core(games, *, required, failures, blocked, pending, identity_ok, stable, sealing=False):
    certified = {g:r for g,r in games.items() if all(r.get(k) for k in
                 ("official","build_match","effective_profile_match","independent_replay"))}
    invalid = bool(failures or not identity_ok or set(games)-set(certified) or
                   not sealing and not pending and not blocked and not stable)
    ledger_error = any(r.get("P46_unverified_questions") or r.get("ordinary_actions",0) > 0 and
                       not r["P46_current_ledger"] for r in certified.values())
    loss = any(not r["qualified"] for r in certified.values())
    status = "FAIL" if invalid else "BLOCKED" if blocked else "NOT_RUN" if pending or sealing else None
    if status is None and set(certified) != set(required):
        status = "FAIL"
    revisions = any(r["P45_confirmed_revisions"] for r in certified.values())
    complete = set(certified) == set(required) and all(r["P46_current_ledger"] for r in certified.values())
    ended = any(r["state"] in ("WIN","GAME_OVER") for r in certified.values())
    resumed = any(r["resumed_ledgers"] for r in certified.values())
    return {"P44":"FAIL" if loss else status or "PASS",
            "P45":status or ("PASS" if revisions else "UNCOVERED"),
            "P46":"FAIL" if ledger_error else status or ("PASS" if complete and ended and resumed else "UNCOVERED")}

"""Replay a numerical port's history from the two receipts before dispatch."""
from scripts.v14_public_prefix import receipt_boundary


VERSION = "numeric_history_version"
FEATURE = "previous-public-action"


def history_version(record):
    if VERSION not in record:
        return 0
    if type(record[VERSION]) is not int or record[VERSION] != 1:
        raise ValueError("Unsupported numeric history protocol")
    return 1


def ordinary(command):
    return type(command) is int and 1 <= command <= 6


def numeric_predecessor(event, receipt, *, command=None):
    """Use the actual command at training and the candidate command at a rejected port."""
    if command is None:
        command = event["action"]
    if not ordinary(command["id"]) or event["before_ref"] is None:
        return None
    if receipt is None:
        raise ValueError("Numeric history needs a verified receipt reader")
    previous, prior = receipt(event["before_ref"])
    if (previous["event_id"] != event["before_ref"] or previous["sequence"] >= event["sequence"]
            or previous["completion"] != "confirmed"):
        raise ValueError("Numeric predecessor is not the preceding confirmed receipt")
    action = previous["action"]["id"]
    if not ordinary(action) or previous["before_ref"] is None:
        return None
    parent, before = receipt(previous["before_ref"])
    if (parent["event_id"] != previous["before_ref"] or parent["sequence"] >= previous["sequence"]
            or parent["completion"] != "confirmed"):
        raise ValueError("Numeric history has a broken receipt chain")
    if receipt_boundary(previous, before, prior) != "continuous" or prior["state"] != "NOT_FINISHED":
        return None
    frame = before["frame"][-1]
    if any(len(f) != len(frame) or any(len(row) != len(frame[0]) for row in f) for f in prior["frame"]):
        return None
    return action


def check_features(features, command, previous):
    current = command["id"]
    if (type(current) is not int or not 0 <= current <= 7 or
            type(features.get("command")) is not int or features["command"] != current):
        raise ValueError("Numeric port changed its current command")
    if ordinary(current) and ordinary(previous):
        if type(features.get(FEATURE)) is not int or features[FEATURE] != previous:
            raise ValueError("Numeric port omitted or changed its settled predecessor")
    elif FEATURE in features:
        raise ValueError("Numeric port crossed a history boundary")


def check_numeric_history(scope, event, receipt, *, command=None, rows=()):
    if history_version(scope):
        if command is None:
            command = event["action"]
        check_features(scope["state"]["features"], command, numeric_predecessor(event, receipt, command=command))
        for row in rows:
            source, _ = receipt(row["event"])
            if source["event_id"] != row["event"] or source["sequence"] >= event["sequence"]:
                raise ValueError("Numeric training history is not an earlier receipt")
            check_features(row["state"]["features"], source["action"], numeric_predecessor(source, receipt))


def reads_predecessor(expression):
    if "before-public-action" in expression.get("input_atoms", ()):
        return True
    # Older typed programs carry only the operator signature.
    for op in expression.get("signature", {}).get("operators", ()):
        descriptor = op.get("descriptor", {})
        if descriptor.get("kind") == "Atom" and descriptor["layout"]["name"] == "before-public-action":
            return True
    return False

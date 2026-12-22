"""Bind already reconstructed cross-language receipts to their original readers in unit tests."""
from types import SimpleNamespace

from scripts.v21_control_lineage import control_lineage
from scripts.v21_scoped_claims import receipt_root


def reviewed(audit, steps, *, reset=None, priority=()):
    sealed = []
    for step in steps:
        d, c, e = step["decision"], step["check"], step["event"]
        answers = c["question_settlement"]["questions"]
        settled = c["scoped_settlement"]
        service = [dict(question=r["question"], verified=True) for r in answers]
        sealed.append(dict(event=e["event_id"], command=e["command_ref"], root=settled["root"], before=e["before_ref"],
                           action=e["action"], group=None, primary=d["task_arbitration"]["choice"]["question"],
                           services=service))
    boundaries = [] if reset is None else [dict(event=reset["event_id"], command=reset.get("command_ref"),
                                               root=receipt_root(reset))]
    return control_lineage(audit, SimpleNamespace(rows=sealed, resets=boundaries),
                           SimpleNamespace(receipts=list(priority)), sealed + boundaries)

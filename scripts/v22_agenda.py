"""Rebuild the command-level service quotient from public offer records."""
import json


def diagram(group, leader, selection, ready):
    questions, votes = {}, {}
    rows, owner = [], None
    for i, item in enumerate(group):
        if owner is None and item == leader:
            owner = i
        q = item["question"]
        vote = item.get("operational_vote", item.get("scientific_question", q))
        ticket = item.get("planning_service")
        role = 0 if ticket is None else {"program": 1, "public_goal": 2}.get(item["source"], 3)
        merit = (item["information"] if item["unit"] == "nats" else
                 item["separation"] if item["unit"] == "excluded_models" else 0)
        program = ticket if role == 1 else {}
        goal = ticket if role == 2 else {}
        rows.append((questions.setdefault(q, len(questions)), votes.setdefault(vote, len(votes)),
                     q in selection, q in ready, role, role == 1 and item["reason"] == "test_program_numeric_step",
                     program.get("repair", False), program.get("step", 0), program.get("forecast_length", 0),
                     goal.get("linked", False), goal.get("binding", False), "receipt_goal" in item,
                     float(merit).hex() if role in (1, 2) else None))
    if owner is None:
        raise ValueError("No original native service supplier")
    return owner, tuple(rows)


def verify_agenda(report, groups, leaders, selection, ready, keys, scores, counts, order):
    shapes = {diagram(groups[k], leaders[k], selection, ready) for k in keys}
    ties = [j+1 for j in order if (scores[j], counts[keys[j]]) == (scores[order[0]], counts[keys[order[0]]])]
    expected = dict(version=1, order=[j+1 for j in order], ties=ties, votes=[counts[k] for k in keys],
                    diagrams=len(shapes), commands=len(keys))
    if json.dumps(report, sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError("Native order, counts, ties or planning quotient differ from the original services")
    return expected

"""Separate a new public question from an answer or change seen before.

Nothing in the outcome registry is passed to either policy. Earlier means all
earlier continuous and boundary endpoints in the published archive order.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v22_meta_kernel import Kernel, transition
from scripts.v22_meta_native import native
from scripts.v22_meta_session import freeze
from tests.bench.v21_unseen_protocol import RESET, canonical, require
from tests.bench.v22_failure_teaching import games, records


def compare(index, root, gate):
    catalog = json.loads(index.read_bytes())
    inputs, images, actions = set(), set(), set()
    totals, cases = defaultdict(Counter), {}
    trace = sha256()
    for batch, game, name, stream in records(catalog, root, games(catalog)):
        for issue in stream:
            cmd = issue.command
            if cmd != RESET:
                ticket, control = active.ask(cmd), removed.ask(cmd)
                require(ticket.before == control.before, "mismatched public input")
                key = ticket.before, cmd
                fresh = key not in inputs
                inputs.add(key)
                trace.update(canonical((batch, name, issue.step, freeze(ticket), freeze(control))))
            reply = next(stream)
            after = reply.image
            current = sha256(after).digest()
            if not reply.aligned:
                if cmd != RESET:
                    active.pay(ticket, None)
                    removed.pay(control, None)
                images.add(current)
                shape = (reply.height, reply.width)
                active = Kernel(shape, after, gate.factor)
                removed = Kernel(shape, after, gate.factor, recursive=False)
                continue
            table = transition(ticket.before, after, active.grid)
            effect = sha256(canonical((active.grid.shape, table))).digest()
            new_frame, new_effect = current not in images, effect not in actions
            if fresh:
                chosen = None if ticket.selected is None else ticket.offers[ticket.selected]
                higher = chosen is not None and len(chosen.program.rules) > 1
                correct = ticket.answer == after
                peer = control.answer == after
                row = Counter(samples=1, changed=int(bool(table)), correct=int(correct),
                              added=int(correct and bool(table)), lost=int(not correct and not table),
                              gained_over_cut=int(correct and not peer), lost_to_cut=int(peer and not correct),
                              method_selected=int(higher), method_correct=int(higher and correct))
                if correct and chosen is not None:
                    count = len(chosen.program.generate().mapping)
                    row["shorter_than_edits"] += int(count < len(table))
                    row["one_entry_per_edit"] += int(count == len(table))
                totals["all"].update(row)
                totals["game/" + game].update(row)
                group = ("new_image" if new_frame else "prior_image") + "/" + (
                    "new_effect" if new_effect else "prior_effect")
                totals[group].update(row)
                if correct and not peer and higher and group not in cases:
                    cases[group] = dict(batch=batch, file=name, step=issue.step, edits=len(table),
                                        entries=count, ticket=freeze(ticket), outcome=current.hex())
            images.add(current)
            actions.add(effect)
            width = len(after)
            windows = tuple(reply.pixels[i:i+width] for i in range(0, len(reply.pixels), width))
            active.pay(ticket, after, windows=windows)
            removed.pay(control, after, windows=windows)
    return dict(native=gate.report(), totals=totals, examples=cases, trace=trace.hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("gap", type=Path)
    args = parser.parse_args()
    with native(args.gap.resolve()) as gate:
        print(json.dumps(compare(args.index, args.root, gate), sort_keys=True))

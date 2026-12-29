"""Audit the native command authority through the public integer protocol."""
from itertools import chain, product
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "python/src"), str(ROOT / "scripts"), str(ROOT)]
from scripts.v21_action_category import ACTION_OPERATIONS
from scripts.v22_authority import rights
from scripts.v22_operational import digest
from tddesc_tools.toolchain import runtime_config
from tests.bench.v22_partition_audit import kernel

HEADER = [[1, 0, 0, 0, 0, 8, -1, -1, 1, 0, 0],
          [2, 0, 0, 0, 0, 0, -1, -1, 1, 11, 12]]
HUGE = 2**256 - 17
TICKET = [3, 11, 12, HUGE, 0, 19, 19, 32, 6, 0, 63, 6, 0, 63]
ISSUE = [3, 11, 12, HUGE, 24, 6, 0, 63]
PAID = ISSUE + [1, 15, 17]
VALID = [[1, 4242, 56, 56, 0, 0, 0], [2, 8, 9, 9, 0, 0, 0], [3, 10, 13, 13, 4, 4, 0]]


def changed(row, pos, value):
    return row[:pos]+[value]+row[pos+1:]


class Authority(unittest.TestCase):
    def setUp(self):
        talk, _ = self.enterContext(kernel(runtime_config(ROOT).with_name("action-category.toml")))
        self.ask = lambda mode, *rows: talk(ACTION_OPERATIONS.index("authority")+1, len(rows),
                                             "authority", [[mode], list(chain.from_iterable(rows))])

    def start(self):
        self.assertEqual(self.ask(1, *HEADER), [1, 3, 1, 0])
        self.assertEqual(self.ask(1, *HEADER)[0], 0)

    def test_only_failed_suppliers_can_be_withdrawn(self):
        self.start()
        for state in product(range(3), repeat=4):
            # Each active source has either no claim, both obligations
            # fulfilled or a correct change with a violated internal hold.
            active = [[1, HUGE+i, 31+i, 53+i, 0, 0, 0] for i in range(4)]
            for adjacent in (0, 1, 2):
                writes, claims, verdict = [], [], []
                issued = 0
                for i, x in enumerate((*state, adjacent)):
                    if x == 0:
                        continue
                    issued += 1
                    if i < 4:
                        writes.append([2, i, 0, 1, 2, 0, 0])
                        if x == 2:
                            writes.append([2, i, 1, 1, 2, 0, 0])
                        claims.extend([[3, *active[i][1:4], 1, 2, 0],
                                       [4, i, 0, 1, 2, 1, issued], [4, i, 1, 1, 1, 1, issued]])
                        verdict.extend([0, 3 if x == 2 else 0])
                    else:
                        if x == 1:
                            writes.append([2, i, 0, 1, 3, 0, 0])
                        claims.extend([[3, 9, 21, 47, 2, 1, 0], [4, i, 0, 1, 3, 1, issued]])
                        verdict.append(2 if x == 2 else 0)
                rows = [[0, len(active), len(writes), issued, 1, 0, 1], *active, *writes, *claims]
                answer = self.ask(7, *rows)
                if 2 in state or adjacent == 2:
                    keep = [i+1 for i, x in enumerate(state) if x != 2]
                    self.assertEqual(answer, [7, 3 if adjacent == 2 else 2, len(keep), *keep, *verdict])
                else:
                    self.assertEqual(answer, [7, 1, 0, *verdict])
        header = [0, 1, 0, 1, 0, 1, 1]
        offer = [1, HUGE, 2, 2, 0, 0, 0]
        claim = [3, HUGE, 2, 2, 1, 1, 0]
        target = [4, 0, 0, 1, 2, 1, 1]
        self.assertEqual(self.ask(7, header, offer, claim, target), [7, 2, 0, 2])
        self.assertEqual(self.ask(7, changed(header, 1, 2), offer, offer, claim, target)[0], 0)
        for i, value in enumerate((2, 0, 1, -1, 1, 3, 4)):
            self.assertEqual(self.ask(7, header, changed(offer, i, value), claim, target)[0], 0)
        for i, value in enumerate((1, 33, 4, 3, 2, 2, 1)):
            self.assertEqual(self.ask(7, header, offer, changed(claim, i, value), target)[0], 0)
        self.assertEqual(self.ask(7, [1, HUGE, 2, 2, 0, 0, 1])[0], 0)
        self.assertEqual(self.ask(2, TICKET), [1, 3, 0])

    def test_independent_group_assessment(self):
        a, b = [-1, HUGE, HUGE, 1], [-2, 2, HUGE, 1]
        for colors in [*product(range(3), repeat=3), (-1, -1, -1)]:
            x, y, z = colors
            rows = [a, [1, 0, 0, x], [1, 4095, 2, y], b, [2, 1, 0, z], [2, 0, 0, x]]
            expected = (-1, -1) if x < 0 else (int((x, y) == (0, 2)), int((z, x) == (0, 0)))
            self.assertEqual(self.ask(8, *rows), [8, expected[0], 1, 1, expected[1], 0, 0])
        member = [1, 7, 8, 8]
        self.assertEqual(self.ask(8, [-1, HUGE, 0, 0], member), [8, 1, 0, 0])
        for rows in ([a], [member], [b, member], [a, member, member], [a, member, [1, 8, 0, -1]],
                     [a, member, b], [a, member, b, [2, 7, 8, 9]], [a, member, b, [2, 7, 9, 8]],
                     [a, member, [-2, HUGE, HUGE, 1], [2, 0, 3, 3]], [[-1, 9, 1, 1], member],
                     [[-1, HUGE, 0, 1], member], [a, member, [-2, 2, HUGE, 0], [2, 0, 3, 3]]):
            self.assertEqual(self.ask(8, *rows)[0], 0)
        for i, value in enumerate((2, 4096, -1, 256)):
            self.assertEqual(self.ask(8, a, changed(member, i, value))[0], 0)

    def test_grounded_paths(self):
        # A separate fixed-point iteration checks the incremental GAP queue.
        choices = [(), ((0, -1),), ((0, 0),), ((0, 1),), ((0, 2),), ((0, 3),),
                   ((1, 1), (2, 3)), ((1, 1), (1, 2), (2, -1)), ((0, 1), (1, -1), (2, 0))]
        for graph in product(choices, repeat=3):
            rows = [[i, p, k] for i, edges in enumerate(graph, 1) for p, k in edges or [(0, 0)]]
            supported = {0}
            for _ in graph:
                for i, edges in enumerate(graph, 1):
                    paths = {p for p, _ in edges if p}
                    if all(k in supported for p, k in edges if not p) and (
                            not paths or any(all(k in supported for q, k in edges if p == q) for p in paths)):
                        supported.add(i)
            self.assertEqual(self.ask(10, *rows), [10, *sorted(supported - {0})])
        for rows in ([[2, 0, 0]], [[1, 0, 2]], [[1, 3, 0]], [[1, -1, 0]], [[1, 1, -2]],
                     [[1, 1, 0], [1, 0, 0]], [[1, 1, 0], [2, 0, 1], [1, 1, 1]]):
            self.assertEqual(self.ask(10, *rows)[0], 0)

    def test_proof_is_only_as_strong_as_its_common_inputs(self):
        def ask(i, n, old, votes):
            return self.ask(11, [i, n], old, *[[j, v] for j, v in enumerate(votes, 1)])

        self.assertEqual(ask(0, 0, [1, -1], []), [11, 0])
        for votes in product([-1, 0, 1], repeat=5):
            common, first, second = votes[0], votes[1:3], votes[3:5]
            expected = min(common, max(min(first), min(second)))
            self.assertEqual(ask(0, 0, [1, -1], votes), [11, min(votes)])
            answer = ask(0, 2, [1, -1], [common])
            if common < 0:
                self.assertEqual(answer, [11, -1])
                continue
            self.assertEqual(answer, [11, 2, common, -1])
            answer = ask(1, 2, answer[2:], first)
            if min(first) < common:
                self.assertEqual(answer, [11, 2, common, min(first)])
                answer = ask(2, 2, answer[2:], second)
            self.assertEqual(answer, [11, expected])
        for rows in ([[0, 0]], [[1, 0], [1, -1]], [[1, 2], [0, 0]], [[0, 2], [-1, -1]],
                     [[0, 2], [1, -1], [1, 2]], [[0, 2], [1, -1], [2, 0]]):
            self.assertEqual(self.ask(11, *rows)[0], 0)

    def test_registration_uses_only_fresh_evidence(self):
        # Reconstruct whole owner records. Dropping one obligation, merely
        # changing its audience, or replaying a tombstone cannot reopen it.
        old = ("q", "door", {"r"}, {"p"})

        def relation(before, now, closed):
            if before == now:
                return 0
            return 2 if closed and now - before else 1

        for closed, origin, watch, reads, proofs in product(
                (0, 1), ("q", "r"), ("door", "lamp"), ({"r"}, set(), {"r", "s"}), ({"p"}, set(), {"t"})):
            new = (origin, watch, reads, proofs)
            inputs = [2, closed, int(origin == old[0]), int(watch == old[1]),
                      relation(old[2], reads, closed), relation(old[3], proofs, closed)]
            for hit, alternatives, intact in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0), (0, 1, 1)):
                if old == new:
                    decision = 0
                elif alternatives and (hit or not intact):
                    decision = -1
                elif hit or closed and reads <= old[2] and proofs <= old[3]:
                    decision = 2
                else:
                    decision = 1
                self.assertEqual(self.ask(12, inputs+[hit, alternatives, intact]), [12, decision, 0])

        for closed, hit in product(range(2), repeat=2):
            self.assertEqual(self.ask(12, [1, closed, 0, 0, 0, 0, hit, 0, 0]), [12, 2 if closed or hit else 1, 0])
        # A new label confined to a blocked path is not a new witness.
        self.assertEqual(self.ask(12, [2, 1, 0, 1, 3, 0, 0, 1, 1]), [12, 2, 0])
        self.assertEqual(self.ask(12, [2, 1, 0, 1, 3, 0, 0, 1, 0]), [12, -1, 0])
        self.assertEqual(self.ask(12, [2, 1, 0, 1, 3, 0, 0, 0, 0])[0], 0)
        self.assertEqual(self.ask(12, [2, 1, 0, 1, 2, 0, 0, 1, 1]), [12, 1, 0])
        # Flat legacy proof vectors may need a posting. Missing declared
        # reads and damaged alternatives must never be silently repaired.
        for posting, flat in product(range(2), repeat=2):
            self.assertEqual(self.ask(12, [3, posting, flat, 0, 0, 0, 0, 0, 0]), [12, 1+posting, flat])
        for posting, *faults in product(range(2), repeat=6):
            self.assertEqual(self.ask(12, [3, posting, 0, 1, *faults]),
                             [12, 2 if posting or any(faults) else 1, 0])
        row = [1, 0, 0, 0, 0, 0, 0, 0, 0]
        self.assertEqual(self.ask(12, row, row)[0], 0)
        for i, value in enumerate((4, -1, 1, 1, 2, 2, -1, 2, 1)):
            self.assertEqual(self.ask(12, changed(row, i, value))[0], 0)
        for invalid in ([2, 0, 1, 1, 2, 0, 0, 0, 0], [3, 0, 1, 1, 0, 0, 0, 0, 0], [3, 0, 1, 0, 0, 0, 0, 1, 0]):
            self.assertEqual(self.ask(12, invalid)[0], 0)

    def test_control_changes_and_recovery(self):
        # Build an independent ledger of accepted grants, refusals and
        # withdrawals. The receipt identity is preserved across every replay.
        for live, support, outside, paths, invalid in product(range(2), range(-1, 2), range(2), (0, 1, 3), range(2)):
            row = [live, support, outside, paths, invalid, HUGE, HUGE, 31, 31, 0, 0, 0, 0]
            expected = 0
            if live and support < 0:
                expected = 2
            if live and support > 0 and outside and paths and not invalid:
                expected = 1
            self.assertEqual(self.ask(13, row), [13, expected])
            stored = row[:9]+[HUGE, 16, 0, HUGE]
            self.assertEqual(self.ask(13, stored), [13, 3 if live and support < 0 else 0])
            self.assertEqual(self.ask(13, changed(stored, 12, 0)), [13, 0])
            self.assertEqual(self.ask(13, changed(stored, 11, 30)), [13, 0])
            self.assertEqual(self.ask(13, changed(row, 11, 30)), [13, 0])
        valid = [1, 1, 1, 1, 0, HUGE, HUGE, 31, 31, 0, 0, 0, 0]
        self.assertEqual(self.ask(13, valid[:9]+[HUGE, 31, 32, 0]), [13, 4])
        self.assertEqual(self.ask(13, valid[:9]+[HUGE, 31, 0, 0]), [13, 4])
        refuted = changed(valid, 1, -1)
        self.assertEqual(self.ask(13, refuted[:9]+[0, 0, 31, 0]), [13, 5])
        self.assertEqual(self.ask(13, refuted[:9]+[HUGE, 30, 31, HUGE]), [13, 6])
        for corrupt in ([0, 0, 31, HUGE], [HUGE, 31, 31, 0], [HUGE, 0, 0, HUGE], [HUGE, 31, 0, HUGE],
                        [HUGE, 30, 31, 0], [HUGE, 30, 0, HUGE+1]):
            self.assertEqual(self.ask(13, refuted[:9]+corrupt)[0], 0)
        self.assertEqual(self.ask(13, valid, valid)[0], 0)
        for i, value in enumerate((2, 2, 2, -1, -1, 0, HUGE+1, 0, 30, -1, -1, -1, -1)):
            self.assertEqual(self.ask(13, changed(valid, i, value))[0], 0)

    def test_scoped_facts_follow_complete_successors(self):
        from scripts.v21_scoped_claims import adjudicate
        status = ("unresolved", "supported", "refuted", "conflict")
        outcomes = {-1: "refuted", 0: "unread", 1: "supported", 2: "awaiting_successor"}

        def check(rows):
            facts = []
            for i, (scope, proof, purpose, reader, seq, group, eligible, outcome, previous) in enumerate(rows, 1):
                fact = dict(id=i, reader=reader, scope=scope, sequence=seq, question="q", purpose="control",
                            eligible=bool(eligible), outcome=outcomes[outcome], group=group, proof=proof)
                if purpose == 2:
                    fact["purpose"] = "motion_return"
                if previous:
                    fact["resolves"] = previous
                facts.append(fact)
            try:
                ref = adjudicate(list(reversed(facts)))["judgment"]
            except ValueError:
                self.assertEqual(self.ask(14, *rows)[0], 0)
                return
            columns = [ref[k] for k in ("support", "against", "proofs", "unread")]
            expected = [14, status.index(ref["status"]), *map(len, columns), *chain.from_iterable(columns)]
            self.assertEqual(self.ask(14, *rows), expected)

        self.assertEqual(self.ask(14, [0]*9), [14, 0, 0, 0, 0, 0])
        cases = [(1, 1, 1), (1, 1, -1), (2, 1, 1), (2, 1, -1), (0, 0, 1), (0, 0, 0)]
        for entries in product(cases, repeat=3):
            check([[1, i, 1, 1, i, *case, 0] for i, case in enumerate(entries, 1)])
        # All partitions of three proofs, crossed with all partitions of
        # their actual event groups. A delayed payment cites only fact one.
        partitions = ((1, 1, 1), (1, 2, 2), (1, 1, 2), (1, 2, 1), (1, 2, 3))
        for evidence in product(((-1, 1), (0, 1), (1, 0), (1, 1), (2, 1)), repeat=3):
            for proofs, groups in product(partitions, repeat=2):
                check([[1, proof, 1, 1, i, group, live, vote, int(i == 3 and evidence[0][0] == 2)]
                       for i, (proof, group, (vote, live)) in enumerate(zip(proofs, groups, evidence), 1)])
        for purpose in (1, 2):
            pending = [1, 1, purpose, 1, 10, 1, 1, 2, 0]
            paid = [1, 1, purpose, 1, 11, 2, 1, 1, 1]
            check([pending, paid])
            check([changed(paid, 8, 2), pending])
            for i, value in enumerate((2, 2, 3-purpose, 2, 10, 0, 2, 3, 3)):
                self.assertEqual(self.ask(14, pending, changed(paid, i, value))[0], 0)
            self.assertEqual(self.ask(14, pending, paid, paid)[0], 0)
            self.assertEqual(self.ask(14, changed(pending, 7, 0), paid)[0], 0)
            self.assertEqual(self.ask(14, changed(pending, 2, 0), changed(paid, 2, 0))[0], 0)

    def test_confidence_counts_absence_per_version(self):
        def evidence(votes):
            yes, no = votes.count(1), votes.count(-1)
            unknown = len(votes)-yes-no
            if no:
                grade = 6 if yes else 5
            elif yes:
                grade = 3 if yes == 1 else 4
            else:
                grade = 2 if votes else 1
            return [grade, yes, no, unknown, int(bool(votes) and yes == len(votes))]

        self.assertEqual(self.ask(15, [0, 0, 0]), [15, 0, 0, 1, 0, 0, 0, 0])
        for votes in product((-1, 0, 1), repeat=6):
            whole, first, second = votes[:2], votes[2:4], votes[4:]
            grades = [evidence(c) for c in (whole, first, second)]
            rows = [[0, 2, 2]] + [[k, i, v] for k, pair in enumerate((whole, first, second))
                                   for i, v in enumerate(pair, 1) if k == 0 or v or i == 1]
            strength = max({4: 3, 3: 2, 2: 1}.get(c[0], 0) for c in grades)
            expected = [15, strength, int(all(v == 1 for v in whole)), *chain.from_iterable(grades)]
            self.assertEqual(self.ask(15, *rows), expected)
        for rows in ([[0, 1, 1]], [[0, 1, 0], [0, 1, 2]], [[0, 1, 0], [0, 1, 1], [0, 1, 1]],
                     [[0, 1, 1], [1, 1, 1], [0, 1, 1]], [[0, 1, 1], [0, 1, 1], [2, 1, 1]],
                     [[0, 2, 1], [0, 1, 1], [0, 2, 1], [1, 1, 1], [1, 1, -1]]):
            self.assertEqual(self.ask(15, *rows)[0], 0)

    def test_confirmation_completion_never_grants_transfer_by_itself(self):
        for done, reproduced, terminal, budget, menu, stage, ready, history, local in product(
                (-1, 0, 1), range(2), range(2), (0, 3), range(2), (1, 2, 3), range(2), range(2), range(2)):
            row = [done, reproduced, terminal, budget, menu, stage, ready, history, local]
            if stage != 2 and (ready or local):
                self.assertEqual(self.ask(16, row)[0], 0)
                continue
            complete = done == 1 if done >= 0 else reproduced
            pair = complete and ready and reproduced and history
            transfer = complete and (pair or local)
            retain = complete and (stage == 1 or transfer)
            status = 1 if complete else 2 if terminal else 3 if not budget else 4 if not menu else 5
            self.assertEqual(self.ask(16, row), [16, status, int(pair), int(transfer), int(retain)])
        row = [1, 1, 0, 1, 1, 2, 1, 1, 1]
        for i, value in enumerate((2, -1, -1, -1, 3, 5, 3, 2, 2)):
            self.assertEqual(self.ask(16, changed(row, i, value))[0], 0)

    def test_confirmation_obligation(self):
        self.assertEqual(self.ask(17, [1, 1, 0]), [17, 1, 0])
        for values in product(range(3), repeat=4):
            for before in product(range(2), repeat=3):
                known = [i for i in range(3) if values[i] != 0]
                prior = [i for i in known if before[i]]
                last = values[3]
                if last == 0:
                    outcome = 2
                elif prior:
                    outcome = 0
                elif values[0] == 0:
                    outcome = 2
                elif last == values[0]:
                    outcome = 0 if last in values[1:3] else 3
                else:
                    outcome = 0 if last in values[:3] else 4
                conflict = last != 0 and any(values[i] != last for i in prior)
                rows = [[int(i == 0), bit, value] for i, (bit, value) in enumerate(zip((*before, 1), values))]
                self.assertEqual(self.ask(17, *rows), [17, outcome, int(conflict)])
        for wrong in ([1, 0, 0], [0, 1, 0], [1, 1, -1], [1, 1, 2]):
            self.assertEqual(self.ask(17, wrong)[0], 0)

    def test_repeat_authorization_and_recovery(self):
        ticket = [1, HUGE, HUGE, HUGE, HUGE, 19, 19, 19, 3, 2, HUGE, HUGE, HUGE, 0, 0, 1, 1]
        revisit = [2, HUGE, HUGE, HUGE, 0, 19, 19, 12, 1, 0, HUGE, HUGE, HUGE, 1, 1, 1, 1]
        study = [3, HUGE, HUGE, HUGE, 0, 0, 0, 0, 2, 1, HUGE, HUGE, HUGE, 0, 0, 0, 0]
        for row in (ticket, revisit, study):
            self.assertEqual(self.ask(18, row), [18, row[0]])
            for i in range(len(row)):
                if row == ticket and i in (13, 14):
                    continue
                new = 19 if (row == revisit and i == 7) else int(not row[i])
                self.assertEqual(self.ask(18, changed(row, i, new))[0], 0)
        self.assertEqual(self.ask(18, ticket, ticket)[0], 0)
        for unknown, status, *same in product(range(2), range(3), *[range(2)]*4):
            expected = 1 if unknown else 2 if status and all(same) else 0
            self.assertEqual(self.ask(19, [unknown, status, *same]), [19, expected])
        invalid = [0, 2, 1, 1, 1, 1]
        for i in range(6):
            self.assertEqual(self.ask(19, changed(invalid, i, 3))[0], 0)

    def test_control_preflight(self):
        for stage, width in enumerate((7, 6, 4, 3, 3), 1):
            for bits in product(range(2), repeat=width):
                if stage == 1:
                    role, joint, *checks = bits
                    expected = 1 if not role else 2 if joint and not all(checks) else 0
                elif stage == 2:
                    refuted, conflict, ports, successor, item, endpoint = bits
                    expected = (3 if refuted or conflict else 0 if not (ports or successor)
                                else 4 if not item else 8 if endpoint else 7)
                elif stage == 3:
                    bound, missing, adopted, effect = bits
                    expected = 5 if not bound else 4 if missing else 9 if adopted and effect else 0
                elif stage == 4:
                    live, refuted, conflict = bits
                    expected = 6 if not live else 3 if refuted or conflict else 0
                else:
                    bound, missing, primary = bits
                    expected = 5 if not bound else 4 if missing else 0
                    if primary and expected:
                        expected = 10
                row = [stage, *bits, *([0] * (7-width))]
                self.assertEqual(self.ask(20, row), [20, expected])
            self.assertEqual(self.ask(20, row, row)[0], 0)
            for i in range(8):
                self.assertEqual(self.ask(20, changed(row, i, 0 if i == 0 else 2 if i <= width else 1))[0], 0)

    def test_goal_lineage(self):
        child = [8, HUGE, 22, 101, 0, 0, 10, 21, 0]
        parent = [7, 10, 21, 101, 54, 54, 0, 0, 0]
        self.assertEqual(self.ask(21, child, parent), [21, 0])
        for grant in (0, 55):
            self.assertEqual(self.ask(21, child, changed(parent, 5, grant)), [21, 1])
        boundary = [8, HUGE, 22, 101, 0, 0, 0, 0, 1]
        self.assertEqual(self.ask(21, boundary), [21, 2])
        self.assertEqual(self.ask(21, child)[0], 0)
        self.assertEqual(self.ask(21, boundary, parent)[0], 0)
        for i, value in enumerate((8, HUGE, 22, 9, 0, -1, 9, 10, 1)):
            self.assertEqual(self.ask(21, child, changed(parent, i, value))[0], 0)

    def test_goal_offer_and_payment(self):
        for ready, voting, same, owner, command in product(range(2), repeat=5):
            action = 5 if command else 6
            row = [1, ready, voting, 22, 22 if same else 23, owner, action, 5, 5, 0, 77, 77, action, 78]
            result = self.ask(22, row)
            if same and not (ready and voting and owner and command):
                self.assertEqual(result[0], 0)
            else:
                expected = 2 if not (ready and voting) else 3 if same else 4
                self.assertEqual(result, [22, expected])
        for status, withdrawn in product(range(3), range(2)):
            outcome = 1 if status == 2 or withdrawn else 2
            self.assertEqual(self.ask(22, [status, 0, 0, 0, 6, 1, 101, 101, 0, withdrawn,
                                          77, 77, 101, 78]), [22, outcome])
        for i, value in enumerate((2, 0, 0, 0, 0, 0, 7, 7, 7, 1, 78, 78, 7, 77)):
            self.assertEqual(self.ask(22, changed(row, i, value))[0], 0)
        for chosen, status, available in product(range(2), range(3), range(2)):
            outcome = 1 if not chosen else 2 if status == 2 else 4 if status and available else 3
            self.assertEqual(self.ask(23, [1, chosen, status, available, 0, 0, 0]), [23, 1, outcome])
        for final, conflict in product(range(2), repeat=2):
            for status, progress, binding, joint in product(range(3), repeat=4):
                answer = self.ask(23, [2, final, status, progress, binding, joint, conflict])
                evidence = (status, binding, joint)
                if final and progress == 0:
                    outcome = 1
                elif final and progress == 2 and status == 1:
                    self.assertEqual(answer[0], 0)
                    continue
                elif conflict:
                    outcome = 2
                elif 2 in evidence:
                    outcome = 3
                elif not all(evidence):
                    outcome = 1
                else:
                    outcome = 4 if final else 5
                self.assertEqual(answer, [23, 2, outcome])
        for bad in ([0, 0, 0, 0, 0, 0, 0], [1, 1, 1, 2, 0, 0, 0], [1, 1, 1, 1, 0, 0, 1]):
            self.assertEqual(self.ask(23, bad)[0], 0)

    def test_source_and_motion_payment(self):
        for observed, missing, overlap in product(range(2), repeat=3):
            expected = 2 if overlap else int(observed and not missing)
            self.assertEqual(self.ask(24, [observed, missing, overlap]), [24, expected])
        self.assertEqual(self.ask(24, [1, 0, -1])[0], 0)
        for stage, width in enumerate((2, 3, 9, 1, 2, 7, 2, 5), 1):
            for bits in product(range(2), repeat=width):
                row = [stage, *bits, *([0] * (9-width))]
                outcome = self.ask(25, row)
                if stage in (1, 6, 7):
                    expected = int(all(bits))
                elif stage == 2:
                    restoring, live, reverse = bits
                    if restoring and not reverse:
                        self.assertEqual(outcome[0], 0)
                        continue
                    expected = 2 if restoring else 3 if not live else 4 if reverse else 5
                elif stage == 3:
                    expected = (6 if not bits[0] else 7 if not all(bits[1:5])
                                else 8 if not all(bits[5:]) else 9)
                elif stage == 4:
                    expected = 10 if bits[0] else 8
                elif stage == 5:
                    expected = 0 if not bits[0] else 1 if bits[1] else 11
                else:
                    expected = 12 if bits[0] else 13 if all(bits[1:]) else 0
                self.assertEqual(outcome, [25, stage, expected])
            for i in range(10):
                self.assertEqual(self.ask(25, changed(row, i, 0 if i == 0 else 2 if i <= width else 1))[0], 0)

    def test_finite_policy(self):
        def node(i, terminal=0, fanout=1):
            return [1, i, 1, 1, 1, terminal, terminal, fanout, 1, 0, 0]

        def state(i):
            return [2, i, 1, 1, 1, 1, 0, 1, 0, 0, 0]

        def edge(i, target, label=1):
            return [3, i, label, target, 1, 1, 0, 0, 0, 0, 0]

        path = [node(1, fanout=2), state(1), edge(1, 2), edge(1, 2, 2), node(2, 1, 0)]
        self.assertEqual(self.ask(26, *path), [26, 0])
        for row, column, value, result in ((0, 3, 0, 2), (0, 4, 0, 3), (0, 8, 0, 9), (0, 9, 1, 9),
                                           (1, 3, 0, 5), (1, 4, 0, 6), (1, 5, 0, 6), (1, 6, 1, 6),
                                           (1, 7, 0, 6), (1, 8, 1, 7), (3, 5, 0, 8), (4, 6, 0, 9)):
            copy = list(path)
            copy[row] = changed(copy[row], column, value)
            self.assertEqual(self.ask(26, *copy), [26, result])
        self.assertEqual(self.ask(26, *path[:-1])[0], 0)
        self.assertEqual(self.ask(26, *path[:3], path[2], path[-1])[0], 0)
        # Enumerate all partial functional graphs on three vertices,
        # retaining only those reached from their root.
        for targets in product(range(4), repeat=3):
            chain_seen = set()
            current = 1
            while current and current not in chain_seen:
                chain_seen.add(current)
                current = targets[current-1]
            if len(chain_seen) < 3:
                continue
            graph = []
            for i, target in enumerate(targets, 1):
                graph += [node(i), state(i), edge(i, target)] if target else [node(i, 1, 0)]
            self.assertEqual(self.ask(26, *graph), [26, 10 if current else 0])

    def test_experiment_entry(self):
        def header(early, locked, version=2):
            return [0, early, locked, version, 4]+[0]*8

        probe = [2, 0, 0, 0, 0, 0, 1, 9, 0, 2, 0, 0, 0]
        for early, locked, history, branch, existing, conflict in product(range(2), repeat=6):
            base = [1, 1, 0, history, 0, 0, 0, 0, 0, 1, 0, 0, 2*conflict]
            alias = [3, existing, 0, 0, 0, 0, 0, 9, 0, 2, 0, 0, 0]
            visual = [4, 0, 0, 0, branch, 0, 0, 0, 1, 3, 41, 0, 0]
            answer = self.ask(27, header(early, locked), base, probe, alias, visual)
            admit = early and not (locked or history or branch)
            self.assertEqual(answer, [27, 4, 5 if history else 1, 1 if admit else 2 if existing else 0,
                                      1 if existing else 2 if admit else 0, 0 if history or branch or conflict else 28])
        alias = [3, 0, 0, 0, 0, 0, 0, 9, 0, 2, 0, 0, 0]
        visual = [4, 0, 0, 0, 1, 1, 0, 0, 0, 3, 41, 0, 0]
        for version, command, repeat in product(range(5), (1, 3), (0, 41, 42)):
            first = [1, 1, 0, 0, 0, 0, 0, 0, 0, command, 0, repeat, 1]
            result = self.ask(27, header(1, 0, version), first, probe, alias, visual)
            eligible = command == 3 or version >= 2 and repeat == 41
            self.assertEqual(result, [27, 4, 1, 0, 0, 20 if eligible else 0])
        for change in ([1]*13, changed(probe, 10, -1), changed(probe, 7, -1), changed(probe, 6, 3)):
            self.assertEqual(self.ask(27, header(1, 0), first, probe, alias, visual, change)[0], 0)

    def test_whole_goal_writer(self):
        for kind, writer in product(range(4), range(3)):
            expected = 0 if kind == 3 or writer == 1 else kind if kind else 3 if writer else 0
            self.assertEqual(self.ask(28, [1, 1, kind, writer, 0, 0]), [28, 1, expected, 0, 0])
        for first, second in product(range(3), repeat=2):
            for colors in product(range(2), repeat=4):
                limits = [first, second]
                counts = [0, 0]
                slots = {}
                rows = [[1, 1, 0, 0, len(colors), 0]]
                result = [0, 0, 0]
                for i, color in enumerate(colors, 1):
                    counts[color] += 1
                    slot = slots.setdefault(color, len(slots)+1)
                    rows.append([2, 1, i, slot, limits[color], 0])
                    if result[0] == 0 and counts[color] > limits[color]:
                        result = [4, i, counts[color]]
                self.assertEqual(self.ask(28, *rows), [28, 1]+result)
        single = [[1, 1, 0, 0, 1, 0], [2, 1, 1, 1, 1, 0]]
        another = [changed(row, 1, 2) for row in single]
        self.assertEqual(self.ask(28, *single, *another), [28, 2, 0, 0, 0, 0, 0, 0])
        self.assertEqual(self.ask(28, *single, [1, 2, 0, 1, 0, 0])[0], 0)
        self.assertEqual(self.ask(28, single[0])[0], 0)
        self.assertEqual(self.ask(28, *single, *single)[0], 0)
        self.assertEqual(self.ask(28, changed(single[0], 4, 2), single[1], [2, 1, 2, 1, 0, 0])[0], 0)

    def test_grounding_requires_every_role(self):
        # Independent monotone closure over three ports, all directed graphs
        # including self-edges, and a separately supplied input.
        for mask in range(512):
            roles = {i: {j for j in (1, 2, 3) if (mask >> (3*(i-1)+j-1)) & 1}
                     for i in (1, 2, 3)}
            rows = []
            for i, deps in roles.items():
                rows.append([i, 0, i, len(deps)+1])
                rows.extend([i, j, key, 0] for j, key in enumerate(sorted(deps), 1))
                rows.append([i, len(deps)+1, 4, 1])
            expected = set()
            while True:
                more = {i for i, deps in roles.items() if deps <= expected} - expected
                if not more:
                    break
                expected.update(more)
            tag, *order = self.ask(29, *rows)
            self.assertEqual(tag, 29)
            self.assertCountEqual(order, expected)
            for j, i in enumerate(order):
                self.assertTrue(roles[i] <= set(order[:j]))
        # Only the first executable producer binds this output. Pinning
        # its cyclic rival alone leaves the goal ungrounded.
        cycle = [[1, 0, 1, 1], [1, 1, 1, 0]]
        self.assertEqual(self.ask(29, *cycle), [29])
        self.assertEqual(self.ask(29, *cycle, [2, 0, 1, 0], [3, 0, 1, 0]), [29, 2])
        for rows in ([cycle[0]], [[1, 0, HUGE, 0]], [[1, 0, 1, HUGE]],
                     [cycle[0], [1, 1, 1, 1]], [cycle[0], [1, 2, 2, 0]],
                     [[1, 0, 1, 2], [1, 1, 2, 1], [1, 2, 2, 1]],
                     [[1, 0, 1, 1], [1, 1, 2, 1], [2, 0, 2, 0]]):
            self.assertEqual(self.ask(29, *rows)[0], 0)
        for n in range(1, 8):
            for kept, allow in product(range(n+1), (0, 1)):
                reuse = kept and allow
                reason = 2 if reuse else 3 if kept else 1
                self.assertEqual(self.ask(30, [n, kept, allow]),
                                 [30, reason, n-kept if reuse else n])
        for row in ([0, 0, 0], [2, -1, 0], [2, 3, 0], [2, 1, 2]):
            self.assertEqual(self.ask(30, row)[0], 0)

    def test_generator_dependencies_cannot_consume_their_own_result(self):
        versions = [1, 1, 1, 2, 2]
        tokens = [10, 11, 12, 13, 14]
        publication = [10, 10, 10, 0, 0]

        def permit(clock, defs=versions, names=tokens, reads=publication):
            return self.ask(31, clock, defs, names, reads)

        for times in product(range(1, 5), repeat=4):
            a, b, c, d = times
            self.assertEqual(permit([0, *times]), [31, int(a < b < c < d)])
        clock = [5, 5, 6, 8, 9]
        self.assertEqual(permit([6, *clock[1:]]), [31, 0])
        for i in range(5):
            self.assertEqual(permit(clock, defs=changed(versions, i, 3)), [31, 0])
            self.assertEqual(permit(clock, names=changed(tokens, i, tokens[(i+1) % 5])), [31, 0])
        self.assertEqual(permit(clock, defs=[1]*5), [31, 0])
        for before, trial in product(range(32), repeat=2):
            allowed = before == 0 and not trial & (4 | 16)
            self.assertEqual(permit(clock, reads=[10, 10, 10, before, trial]), [31, int(allowed)])
        for invalid in (changed(publication, 3, -1), changed(publication, 4, 32)):
            self.assertEqual(permit(clock, reads=invalid)[0], 0)
        self.assertEqual(self.ask(31, clock)[0], 0)

    def test_early_withdrawals(self):
        stale = [3, 11, 8, 9, 0]
        good = [3, 11, 9, 9, 9]
        expired = [3, 11, HUGE, HUGE+1, HUGE+2]
        self.assertEqual(self.ask(9, good)[0], 0)
        self.start()
        for i, wrong in enumerate([2, 12, 0, 0, -1]):
            self.assertEqual(self.ask(9, stale, changed(good, i, wrong))[0], 0)
        self.assertEqual(self.ask(9, good), [9, 3])
        self.assertEqual(self.ask(9, stale, stale)[0], 0)
        self.assertEqual(self.ask(9, stale, good, expired), [9, 3, 1, 3])
        self.assertEqual(self.ask(9, changed(stale, 4, 9))[0], 0)
        self.assertEqual(self.ask(9, good), [9, 3])
        self.assertEqual(self.ask(2, TICKET), [1, 3, 0])
        self.assertEqual(self.ask(9, good)[0], 0)
        self.assertEqual(self.ask(3, *VALID)[0], 0)
        self.assertEqual(self.ask(3, [2, 9, 9, 9, 0, 0, 0]), [2, 3, 0])
        self.assertEqual(self.ask(4, ISSUE), [4, 3, 6, 0, 63])
        self.assertEqual(self.ask(5, PAID), [1, 4, 2, 1])
        self.assertEqual(self.ask(9, [4, 15, 8, 9, 9]), [9, 4])

    def test_frozen_prefix(self):
        self.assertEqual(self.ask(2, TICKET)[0], 0)
        self.start()
        for pos, v in enumerate([2, 12, 13, 0, 1, 12, 0, 31, 5, 1, 60, 4, 7, 8]):
            self.assertEqual(self.ask(2, changed(TICKET, pos, v))[0], 0)
        for x, y in ((-1, 7), (3, 64)):
            self.assertEqual(self.ask(2, TICKET[:8]+[6, x, y]*2)[0], 0)
        self.assertEqual(self.ask(2, TICKET), [1, 3, 0])
        self.assertEqual(self.ask(2, TICKET)[0], 0)
        self.assertEqual(self.ask(4, ISSUE)[0], 0)
        self.assertEqual(self.ask(3, *VALID), [2, 3, 0])
        for i, value in enumerate([4, 33, 31, HUGE+1, 0, 2, 2, 1]):
            self.assertEqual(self.ask(4, changed(ISSUE, i, value))[0], 0)
        self.assertEqual(self.ask(4, ISSUE), [4, 3, 6, 0, 63])
        self.assertEqual(self.ask(4, ISSUE)[0], 0)
        self.assertEqual(self.ask(2, TICKET)[0], 0)
        self.assertEqual(self.ask(3, *VALID)[0], 0)
        for i, value in enumerate([4, 33, 31, HUGE+1, 23, 2, 2, 1, 2, 11, 0]):
            self.assertEqual(self.ask(5, changed(PAID, i, value))[0], 0)
        self.assertEqual(self.ask(5, PAID), [1, 4, 2, 1])
        self.assertEqual(self.ask(5, PAID)[0], 0)
        self.assertEqual(self.ask(2, TICKET)[0], 0)
        self.assertEqual(self.ask(2, [4, 15, 17, 0, 0, 18, 18, 0]+[0, -1, -1]*2), [1, 4, 0])
        self.assertEqual(self.ask(3, [0]*7), [2, 4, 0])
        reset = [4, 15, 17, 0, 0, 0, -1, -1]
        self.assertEqual(self.ask(4, reset), [4, 4, 0, -1, -1])
        self.assertEqual(self.ask(5, reset+[1, 45, 47]), [1, 5, 3, 1])

    def test_each_public_menu(self):
        self.start()
        revoked = 0
        for mask in range(128):
            for action in range(1, 8):
                cmd = [6, 63, 0] if action == 6 else [action, -1, -1]
                row = [3, 11, 12, HUGE+revoked, revoked, 1, 1, mask]+cmd*2
                answer = self.ask(2, row)
                if mask & (1 << (action-1)):
                    self.assertEqual(answer, [1, 3, revoked])
                    self.assertEqual(self.ask(3, [2, 1, 97+revoked, 0, 0, 0, 0]), [3, 3, 1])
                    revoked += 1
                else:
                    self.assertEqual(answer[0], 0)
        self.assertEqual(revoked, 448)

    def test_withdraw_each_source(self):
        self.start()
        for i, changed_index in enumerate([0, 1, 2, 2]):
            request = TICKET[:3]+[HUGE+i, i]+TICKET[5:]
            self.assertEqual(self.ask(2, request), [1, 3, i])
            rights = [changed(r, 1, r[1]+i) for r in VALID]
            lost = rights[changed_index]
            if i == 3:
                lost[6] = 1
            elif i == 2:
                lost[5] += 1
            else:
                lost[3] = 0 if i == 1 else 78
            self.assertEqual(self.ask(3, *rights), [3, 3, changed_index+1])
            self.assertEqual(self.ask(2, changed(request, 4, i+1))[0], 0)
            self.assertEqual(self.ask(4, ISSUE)[0], 0)

    def test_resume_pending_revisions(self):
        self.start()
        row = [3, 11, HUGE, 2, 8, 9, 0, 0, 0, 0]
        self.assertEqual(self.ask(6, row, row)[0], 0)
        self.assertEqual(self.ask(6, row), [1, 3, 1])
        self.assertEqual(self.ask(6, row)[0], 0)
        self.assertEqual(self.ask(2, changed(TICKET, 4, 1))[0], 0)
        self.assertEqual(self.ask(2, [3, 11, 12, 48, 1]+TICKET[5:]), [1, 3, 1])
        self.assertEqual(self.ask(3, *VALID)[0], 0)

    def test_generated_source_retraction(self):
        self.start()
        expired = [5, 1, 172, 173, 0, 0, 0]
        self.assertEqual(self.ask(2, TICKET), [1, 3, 0])
        for i, bad in ((0, 6), (1, 2), (3, 0), (4, 1), (6, 1)):
            self.assertEqual(self.ask(3, changed(expired, i, bad))[0], 0)
        self.assertEqual(self.ask(3, *VALID, expired), [3, 3, 4])
        self.assertEqual(self.ask(4, ISSUE)[0], 0)
        self.assertEqual(self.ask(2, [3, 11, 12, 48, 1]+TICKET[5:]), [1, 3, 1])
        self.assertEqual(self.ask(3, changed(expired, 3, 172))[0], 0)
        self.assertEqual(self.ask(3, *VALID, changed(expired, 2, 173)), [2, 3, 0])

    def test_transfer_retraction(self):
        self.start()
        lost = [4, 1, 172, 173, 0, 0, 0]
        self.assertEqual(self.ask(2, TICKET), [1, 3, 0])
        self.assertEqual(self.ask(3, *VALID, lost), [3, 3, 4])
        self.assertEqual(self.ask(4, ISSUE)[0], 0)

    def test_transfer_recovery(self):
        self.start()
        lost = [4, 1, 172, 173, 0, 0, 0]
        self.assertEqual(self.ask(6, [3, 11, HUGE, *lost]), [1, 3, 1])
        self.assertEqual(self.ask(2, [3, 11, 12, 48, 1]+TICKET[5:]), [1, 3, 1])
        self.assertEqual(self.ask(3, changed(lost, 3, 172))[0], 0)
        self.assertEqual(self.ask(3, *VALID, changed(lost, 2, 173)), [2, 3, 0])

    def test_unknown_quarantines_live(self):
        self.start()
        self.ask(2, TICKET)
        self.ask(3, *VALID)
        self.ask(4, ISSUE)
        self.assertEqual(self.ask(5, ISSUE+[0, 0, 0]), [5, 3, 1, 0])
        self.assertEqual(self.ask(4, ISSUE)[0], 0)
        self.assertEqual(self.ask(1, *HEADER)[0], 0)
        self.assertEqual(self.ask(5, PAID)[0], 0)

    def test_unknown_quarantines_restart(self):
        self.assertEqual(self.ask(1, *HEADER, ISSUE+[0, 0, 0]), [5, 3, 1, 0])
        self.assertEqual(self.ask(2, TICKET)[0], 0)

    def test_rebuild_confirmed_only_once(self):
        for pos, value in ((0, 2), (1, 13), (2, 22), (3, 0), (4, 0), (6, 64), (7, -1), (8, 8),
                           (9, 11), (10, 0)):
            self.assertEqual(self.ask(1, *HEADER, changed(PAID, pos, value))[0], 0)
        self.assertEqual(self.ask(1, *HEADER, PAID, PAID)[0], 0)
        self.assertEqual(self.ask(1, [1, 0, 0, 0, 0, -1, -1, -1, 2, 0, 0], HEADER[1])[0], 0)
        local = [4, 15, 17, 0, 0, -1, -1, -1, 2, 0, 0]
        self.assertEqual(self.ask(1, *HEADER, PAID, local), [1, 5, 2, 1])
        self.assertEqual(self.ask(2, TICKET)[0], 0)


class QualificationAudit(unittest.TestCase):
    def test_generated_read_right(self):
        route = dict(reads=["a", "b"], scope=digest(["a", "b"]))
        ticket = dict(task_arbitration={}, generated_route=route)
        self.assertEqual(rights(ticket), [dict(kind=5, scope=None, version=route["scope"], count=0)])
        for reads in (["b"], ["b", "a"], ["a", "b", "b"]):
            route["reads"] = reads
            with self.assertRaises(ValueError):
                rights(ticket)

    def test_transfer_right(self):
        transfer = dict(version=2, active="active", archived=["a", "b"])
        ticket = dict(task_arbitration={}, adjacent_effect=dict(transport=transfer))
        self.assertEqual(rights(ticket), [
            dict(kind=4, scope=None, version=digest(["active", ["a", "b"]]), count=0)])
        transfer["version"] = 1
        self.assertEqual(rights(ticket), [])

    def test_preserve_origins_and_binding(self):
        grant = dict(scope="b", grant="bb", mode="adopt")
        candidates = [dict(ready=True, question=1, control_use=grant),
                      dict(ready=True, question=1, control_recheck=dict(scope="a", grant="aa")),
                      dict(ready=True, question=2, control_use=grant),
                      dict(ready=True, question=3, control_recheck=dict(scope="c", grant="cc")),
                      dict(ready=False, question=2, control_recheck=dict(scope="d", grant="dd"))]
        version = digest([["e"], ["u", "v"]])
        proof = dict(scope=dict(version=version, events=["e"], roots=["u", "v"]), stamp=dict(trials=9))
        decision = dict(member_observer=dict(methods=["one"]),
                        task_arbitration=dict(ranking_ready=[1], served=[2], candidates=candidates),
                        adjacent_effect=dict(operational=proof))
        self.assertEqual(rights(decision), [
            dict(kind=1, scope=None, version=digest(["one"]), count=0),
            dict(kind=2, scope="a", version="aa", count=0),
            dict(kind=2, scope="b", version="bb", count=0),
            dict(kind=3, scope=None, version=version, count=9)])
        proof["scope"]["roots"].append("later")
        with self.assertRaises(ValueError):
            rights(decision)

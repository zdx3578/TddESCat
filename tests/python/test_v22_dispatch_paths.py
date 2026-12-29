"""The two branches must earn separate authority, preserve every target and close on the first lost premise."""
import unittest

from scripts.v22_generated_routes import use_key
from tests.bench.v22_dispatch_paths import goal, license_for, path_at, comparison, prospect, destination
from tests.bench.v22_handoff_arms import sample


def command(a):
    return [a, -1, -1]


def prior(cells=(4, 4, 5)):
    return dict(frame=[[list(cells)]], state="NOT_FINISHED", available_actions=[1, 2, 3],
                levels_completed=0, full_reset=False)


def source():
    e = dict(phase=0, prior=4, value=6, members=[[0, 0], [1, 0]], guards=[[2, 0, 5]])
    return dict(effect=e, command=command(2), key=use_key(command(2), e))


def rows():
    ticket = dict(command=command(2), step=1, event="a", segment=1, boundary="continuous", service="served",
                  direct=True, markers=dict(same_command="b", same_members="c"))
    return ticket, [dict(event=name, action=command(2), segment=1, step=i, boundary="continuous")
                    for i, name in enumerate(("a", "b", "c"), 1)]


class Paths(unittest.TestCase):
    def test_stop_at_first_public_consumer_or_report_no_opportunity(self):
        ticket, items = rows()
        self.assertEqual(path_at(ticket, items), ("same_members", items[1:]))
        ticket["markers"]["same_members"] = None
        self.assertEqual(path_at(ticket, items), ("same_command", items[1:2]))
        ticket["markers"]["same_command"] = None
        self.assertEqual(path_at(ticket, items), ("none", []))
        with self.assertRaises(ValueError):
            path_at(dict(ticket, direct=False), items)

    def test_no_command_or_segment_substitution(self):
        for name, value in (("action", command(3)), ("segment", 2), ("boundary", "terminal")):
            ticket, items = rows()
            items[-1][name] = value
            with self.assertRaises(ValueError):
                path_at(ticket, items)

    def test_no_family_level_authorization_for_clicks_or_extra_steps(self):
        valid = dict(prior(), available_actions=[6])
        self.assertEqual(license_for([6, 2, 0], valid, 1), "eligible")
        self.assertEqual(license_for([6, 3, 0], valid, 1), "unavailable")
        self.assertEqual(license_for(command(2), valid, 1), "unavailable")
        self.assertEqual(license_for([6, 2, 0], valid, 0), "budget")
        self.assertEqual(license_for([6, 2, 0], dict(valid, state="WIN"), 5), "boundary")

    def test_preserve_endpoint_obligations_and_actual_member_hits(self):
        scope = dict(reads=[[2, 0, 5]], endpoint=[[2, 0, 5]], throughout=[])
        frames = [[[6, 6, 7]], [[4, 6, 5]]]
        g = goal(source(), scope, prior(), frames)
        self.assertEqual((g["total"], g["initial"], g["hits"], g["net"]), (2, 0, 1, 1))
        self.assertFalse(g["complete"])
        self.assertEqual((g["outside"], g["transient"], g["visits"]), (0, 1, 1))
        self.assertEqual((g["drift"], g["guard"], g["held_violations"]), (0, 0, 0))
        scope["throughout"] = [[2, 0, 5]]
        g = goal(source(), scope, prior(), frames)
        self.assertEqual(g["held_violations"], 1)
        self.assertEqual(g["drift"], 0)

    def test_invalid_arm_cannot_pay_other_or_claim_control(self):
        measured = dict(progress=0, whole=dict(net=2, hits=2, complete=True, outside=1),
                        final=dict(same_members=True, same_role=True, member_errors=0, errors=0))
        a = dict(status="complete", reproduced=True, result=measured)
        b = dict(status="complete", reproduced=None, result=dict(measured, final=dict(
            same_members=False, same_role=False, member_errors=None, errors=3)))
        record = comparison(a, b)
        self.assertIsNone(record["member_errors"])
        self.assertEqual(record["errors"], -3)
        self.assertFalse(record["both_members"])
        self.assertIsNone(comparison(dict(a, reproduced=False), b))
        self.assertIsNone(comparison(a, dict(b, status="unavailable")))


    def test_measured_same_members_need_not_satisfy_the_original_guard(self):
        original = source()
        response = prior((6, 6, 5))
        first = sample(prior(), response, command(2), "opened", "prior")
        claim = prospect(original, [first], prior(), command(2))
        self.assertTrue(claim["same_members"])
        self.assertFalse(claim["same_role"])
        out = destination(original, [first], prior(), claim, response, first, selected=True)
        self.assertFalse(out["billed"])
        self.assertEqual(out["member_errors"], 0)
        with self.assertRaises(ValueError):
            destination(original, [first], prior(), claim, response, first, selected=False)
        with self.assertRaises(ValueError):
            destination(original, [first], prior(), dict(claim, output="claimed"), response, first, selected=True)


if __name__ == "__main__":
    unittest.main()

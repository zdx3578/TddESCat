import unittest

from tests.bench.v22_unpaid_extension import applications, records


def selection():
    case = dict(reader="child", member=2, purpose="terminal", expected=7, key=[0, 1], status="issued")
    committed = dict(command=[3, -1, -1], sequence=50, before="before", capability="signature", offers=[case])
    row = dict(generation=2, id="child", purpose="terminal", members=[2], expected=7, inputs=[0, 1])
    issue = dict(plan=dict(before="before", sequence=50, command=[3, -1, -1], calls=[row]),
                 ticket=dict(capability=dict(seal="signature")))
    return committed, row, issue


class ExtensionTests(unittest.TestCase):
    def test_issue_matches_actual_multiplicity_and_precommitted_reader(self):
        choice, row, issue = selection()
        self.assertEqual(len(applications(choice, issue, {"child"})), 1)
        for change in (dict(members=[2, 4]), dict(expected=9), dict(inputs=[1, 1]), dict(generation=1)):
            altered = dict(issue, plan=dict(issue["plan"], calls=[dict(row, **change)]))
            with self.assertRaises(ValueError):
                applications(choice, altered, {"child"})

    def test_payment_uses_only_commanded_members_and_actual_pixels(self):
        choice, row, issue = selection()
        uses = applications(choice, issue, {"child"})
        check = dict(uses=[dict(row, actual=6, status="refuted")], event="after", group="after",
                     withdrawn=[dict(id="child", members=[2], cause="refutation")], repairs=[])
        data = dict(frame=[[[1, 6]]])
        result = records(uses, check, {}, data)
        self.assertEqual(result[0]["actual"], 6)
        self.assertTrue(result[0]["withdrawn"])
        with self.assertRaises(ValueError):
            records(uses, dict(check, withdrawn=[]), {}, data)
        with self.assertRaises(ValueError):
            records(uses, check, {}, dict(frame=[[[1, 5]]]))

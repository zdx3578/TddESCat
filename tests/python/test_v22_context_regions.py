"""A witnessed boundary revision and transport to a real adjacent prefix."""
import unittest

from scripts.v22_context_regions import transport, choose, axes, grade


def program():
    source = [[9, 9, 3, 0, 1]]
    later = [[9, 3, 3, 0, 1]]
    end = [[1, 0, 9, 3]]
    target = [[0, 0, 9, 3]]
    gesture = [[3, 0, 0, 4]]
    cls = dict(id="letter", endpoint=end, windows=[gesture, end, [[3, 0, 4, 0]], []])
    return source, later, end, target, cls


def boundary():
    past = dict(commands=[[6, 1, 3], [6, 2, 3]], proposals=[
        dict(command=[6, 1, 4], kind="neighbor", program="x", witness=[1]),
        dict(command=[6, 2, 4], kind="neighbor", program="x", witness=[2])])
    schedule = [[6, 1, 3], [6, 2, 3], [6, 1, 4], [6, 2, 4]]
    classes = [dict(id="x", members=[1, 2]), dict(id="y", members=[3, 4])]
    current = dict(commands=schedule, classes=classes, proposals=[
        dict(command=[6, 3, 4], program="x", kind="neighbor", witness=[5]),
        dict(command=[6, 3, 2], program="x", kind="neighbor", witness=[5]),
        dict(command=[6, 4, 3], program="x", kind="product", witness=[1, 5])],
        disputed=[dict(command=[6, 4, 5], options=[dict(program="x"), dict(program="y")]),
                  dict(command=[6, 5, 5], options=[dict(program="y"), dict(program="x")])])
    current["commands"].append([6, 3, 3])
    classes[0]["members"].append(5)
    return past, current


class ContextTests(unittest.TestCase):
    def test_no_copy_of_old_shared_effect_and_order_preserved(self):
        first, second, old, now, cls = program()
        shifted = transport(first, second, old, now, cls)
        self.assertEqual(shifted["endpoint"], now)
        self.assertEqual(shifted["windows"][1], now)
        self.assertEqual(shifted["windows"][-1], [])
        self.assertEqual(shifted["windows"][0], cls["windows"][0])
        self.assertRaises(ValueError, transport, first, first, old, now, cls)
        self.assertRaises(ValueError, transport, first, second, old, [], cls)
        self.assertRaises(ValueError, transport, first, second, old, now, dict(cls, windows=[old, old]))
        self.assertRaises(ValueError, transport, first, second, old, [[3, 0, 0, 4]], cls)

    def test_rivals_and_feedback_change_choices_before_replies(self):
        prior, current = boundary()
        decisions = choose(prior, current)
        self.assertEqual(len(decisions["selected"]), len(decisions["without"]))
        self.assertEqual(decisions["selected"][0][-1], 5)
        self.assertNotIn(decisions["selected"][0], decisions["without"])
        revised = next(r for r in decisions["rows"] if r["command"] == [6, 3, 4])
        self.assertEqual((revised["expected"], revised["prior"], revised["teachers"]), (["y"], ["x"], [3, 4]))
        current["classes"][1]["members"].remove(4)
        current["classes"][0]["members"].append(4)
        result = choose(prior, current)
        self.assertFalse(any(r["kind"] == "revised" for r in result["rows"]))

    def test_identifying_axes_and_endpoint_only_control(self):
        commands = [[6, 0, 0], [6, 1, 0], [6, 0, 1]]
        self.assertEqual(axes(commands, [1, 2, 2])["keys"], [[1, 2]])
        self.assertEqual(axes(commands, [1, 2, 1])["keys"], [[1]])
        self.assertEqual(axes(commands, [1, 1, 1])["keys"], [[]])
        frame, _, _, _, cls = program()
        result = grade(frame, cls, [[[9, 3, 3, 0, 1]]])
        self.assertTrue(result["endpoint"])
        self.assertFalse(result["window"])
        self.assertIsNone(grade(frame, cls, None))

    def test_bound_comparison_includes_missing_answers_and_substitutions(self):
        from scripts.v22_context_trials import compare
        frame, later, old, now, x = program()
        y = dict(id="simple", endpoint=old, windows=[old])
        projections = [transport(frame, later, old, now, u) for u in (x, y)]
        issued = [[6, 0, 0], [6, 1, 0], [6, 2, 0]]
        question, revision, previous = issued
        rows = [dict(command=question, expected=["letter", "simple"], prior=[], teachers=[], kind="disputed"),
                dict(command=revision, expected=["simple"], prior=["letter"], teachers=[1, 2], kind="revised"),
                dict(command=previous, expected=["letter"], prior=["letter"], teachers=[], kind="neighbor")]
        policy = dict(rows=rows, selected=issued[:2], without=issued[1:])
        answers = {tuple(c): [[[3, 3, 3, 0, 1]]] for c in issued}
        result = compare(later, frame, projections, policy, answers, now, [x, y], ["a", "b"])
        self.assertEqual(result["scores"]["selected"]["known"], 1)
        self.assertEqual(result["scores"]["selected"]["explained"], 1)
        self.assertEqual(result["scores"]["selected"]["window"], 1)
        self.assertEqual(result["scores"]["without"]["window"], 0)
        self.assertEqual(result["scores"]["without_revision"]["window"], 0)
        self.assertEqual(result["scores"]["selected_without_transport"]["endpoint"], 0)
        self.assertEqual(result["uses"][1]["sources"], ["a", "b"])
        empty = {c: None for c in answers}
        masked = compare(later, frame, projections, policy, empty, now, [x, y], ["a", "b"])
        self.assertEqual(masked["scores"]["all"].get("known", 0), 0)
        self.assertEqual(masked["scores"]["selected"]["unknown"], 2)
        self.assertRaisesRegex(ValueError, "order", compare, later, frame, projections, policy,
                               dict(reversed(list(answers.items()))), now, [x, y], ["a", "b"])

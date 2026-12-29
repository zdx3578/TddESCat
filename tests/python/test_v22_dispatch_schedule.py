import unittest

from tests.bench.v22_dispatch_schedule import align, appointments


class Schedule(unittest.TestCase):
    def test_both_sides_must_have_sealed_openings(self):
        payment = dict(direct=True, proofs=[dict(sha256="s"), dict(sha256="a")])
        actual = dict(kind="experiment", served=True, direct=True, proposed=[2, -1, -1], selected=[2, -1, -1],
                      without=[1, -1, -1], changed=True, companion=False, pair=payment)
        evidence = dict(command=actual["proposed"], service="served", direct=True)
        align(evidence, actual)
        for invalid in (dict(actual, proposed=[3, -1, -1]), dict(actual, companion=True),
                        dict(actual, kind="prepare"), dict(actual, without=actual["selected"]),
                        dict(actual, pair=dict(payment, proofs=[dict(sha256="a")]*2))):
            with self.assertRaises(ValueError):
                align(evidence, invalid)

    def test_appointment_rejects_intervening_reset(self):
        stream = [dict(event="opening", action=(3, -1, -1)), dict(event="interruption", action=(0, -1, -1)),
                  dict(event="later", action=(3, -1, -1))]
        later = dict(event="later", action=[3, -1, -1], decision="d")
        with self.assertRaises(ValueError):
            appointments(stream, 0, [later])
        stream.pop(1)
        stream[1]["decision"] = "d"
        later.update(step=4, prefix="p")
        stream[1].update(step=4, prefix="p")
        self.assertEqual(appointments(stream, 0, [later])[0]["action"], [3, -1, -1])


if __name__ == "__main__":
    unittest.main()

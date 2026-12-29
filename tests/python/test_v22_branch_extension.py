import unittest

from tests.bench.v22_branch_extension import GAME, RECOVERY, ahead, decide, route, local, continuation


class ForwardExtension(unittest.TestCase):
    def test_registered_supplement_keeps_the_replayed_session(self):
        prior=dict(game_id=GAME,guid=RECOVERY)
        raw=dict(state="NOT_FINISHED",available_actions=[1,2,3])
        self.assertEqual(continuation(prior,raw),dict(prior,**raw))
        self.assertRaises(ValueError,continuation,dict(prior,guid="other"),raw)
        self.assertRaises(ValueError,continuation,dict(prior,game_id="other"),raw)

    def test_no_repeat_or_retrospective_label(self):
        base=dict(eligible=True,fresh=True,ordinary=True,expected=0,original=1,command=[2,-1,-1],changed=True)
        self.assertIsNone(decide([dict(base,fresh=False)],2,[],[2,-1,-1]))
        self.assertIsNone(decide([dict(base,eligible=False)],2,[],[2,-1,-1]))
        self.assertIsNone(decide([dict(base,changed=False)],2,[],[2,-1,-1]))
        self.assertEqual(decide([base],2,[],[2,-1,-1]),[2,-1,-1])
        self.assertIsNone(decide([dict(base,ordinary=False)],2,[],[2,-1,-1]))

    def test_observed_preparation_only(self):
        marks = [bytes([1])*4096, bytes([2])*4096, bytes([1])*4096,
                 bytes([3])*4096,bytes([3])*4096,bytes([1])*4096]
        cmds = [[a,-1,-1] for a in (1,2,3,4,5)]
        program = route(marks,cmds,84)
        self.assertEqual(program["from_step"],2)
        self.assertEqual(program["prepare"],[[3,-1,-1],[4,-1,-1]])
        self.assertRaises(ValueError,route,marks,cmds[:-1],84)
        self.assertEqual(local(marks[0],1),[1,-1,-1,1,1])

    def test_abort_mismatched_or_repeated_preparations(self):
        command=[1,-1,-1]
        row=dict(eligible=False,ordinary=True,fresh=True,expected=None,original=None,command=command,changed=False)
        self.assertEqual(decide([row],0,[command],[2,-1,-1]),command)
        self.assertIsNone(decide([dict(row,ordinary=False)],0,[command],[2,-1,-1]))
        self.assertIsNone(decide([dict(row,fresh=False)],0,[command],[2,-1,-1]))
        self.assertFalse(ahead([1,2,2],[1,1,2]))
        self.assertTrue(ahead([1,2,2],[1,2,2]))

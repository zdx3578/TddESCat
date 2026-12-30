from copy import deepcopy
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from tests.bench.v22_cold_sdk import Exchange


class PaperTrail(unittest.TestCase):
    def test_commands_are_durable_before_the_call_and_reopen_cannot_dispatch(self):
        with TemporaryDirectory() as dest:
            path = Path(dest)/"records.jsonl.gz"
            api = Mock()
            api.call.return_value = dict(frame=[[[1]]], state="NOT_FINISHED", levels_completed=0,
                                         full_reset=True, win_levels=2, available_actions=[1, 2],
                                         action_input=dict(id=0, data={}))
            request = dict(source="signed", signatures=[])
            with Exchange(path, api, "game") as wire:
                raw = wire.step(0, [0, -1, -1], request)
                wire.close_step(0, dict(timestamp="committed"))
            self.assertEqual(api.call.call_count, 1)
            with Exchange(path, None, "game") as review:
                self.assertEqual(raw, review.step(0, [0, -1, -1], deepcopy(request)))
                review.close_step(0, dict(timestamp="committed"))
            self.assertEqual(api.call.call_count, 1)
            with self.assertRaises(FileExistsError), Exchange(path, api, "game"):
                pass
            with self.assertRaises(ValueError), Exchange(path, None, "game") as audit:
                audit.step(0, [0, -1, -1], dict(request, signatures=[1]))
            with self.assertRaises(ValueError), Exchange(path, None, "game") as audit:
                audit.step(0, [0, -1, -1], request)
            with gzip.open(path, "ab") as stream:
                stream.write(b"{}\n")
            with self.assertRaises(ValueError), Exchange(path, None, "game") as audit:
                audit.step(0, [0, -1, -1], request)
                audit.close_step(0, dict(timestamp="committed"))

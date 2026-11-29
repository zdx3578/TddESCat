from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.public25_cpu.watch_native import advance, empty_prefix


class NativeReceiptWatch(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.public = Path(tmp.name)
        for folder in ("events", "commands", "blobs"):
            (self.public / folder).mkdir()
        self.state = empty_prefix()
        self.record(2, 0, "confirmed")
        self.record(3, 6, "sent")

    def record(self, seq, action, completion):
        game = "controlled"
        command = f"c{seq:09d}"
        ref = "e-a-" + command
        body = {"game_id": game}
        params = {"id": action}
        if action == 6:
            params.update(x=4, y=7)
            body.update(x=4, y=7)
        request = json.dumps(body)
        raw = json.dumps(dict(state="NOT_FINISHED", levels_completed=0, game_id=game,
                              guid="session", action_input=params)).encode()
        blob = sha256(raw).hexdigest()
        event = dict(event_id=ref, command_ref=command, sequence=seq, completion="confirmed", action=params,
                     before_ref=f"e-a-c{seq-1:09d}" if seq > 2 else None, request_sha256=sha256(request.encode()).hexdigest(),
                     response_blob=blob)
        cmd = dict(event, completion=completion, command_id=command, expected_game_id=game,
                   kind="action" if action else "reset", path="/api/cmd/ACTION6" if action else "/api/cmd/RESET",
                   request_body=request)
        (self.public / "blobs" / blob).write_bytes(raw)
        for folder, name, data in (("commands", command, cmd), ("events", ref, event)):
            (self.public / folder / (name + ".json")).write_text(json.dumps(data))

    def test_visible_tail_is_counted_only_once_after_confirmation(self):
        for _ in range(2):
            result = advance(self.public, "controlled", self.state, live=True)
            self.assertEqual((result["resets"], result["actions"], result["ordinal"]), (1, 0, 2))
            self.assertEqual(result["awaiting_confirmation"], "e-a-c000000003")
        self.record(3, 6, "confirmed")
        for _ in range(2):
            result = advance(self.public, "controlled", self.state, live=True)
            self.assertEqual((result["resets"], result["actions"], result["ordinal"]), (1, 1, 3))
            self.assertNotIn("awaiting_confirmation", result)

    def test_finished_or_nonterminal_unconfirmed_command_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "Command binding differs"):
            advance(self.public, "controlled", self.state, live=False)
        self.record(4, 6, "confirmed")
        with self.assertRaisesRegex(ValueError, "Command binding differs"):
            advance(self.public, "controlled", self.state, live=True)

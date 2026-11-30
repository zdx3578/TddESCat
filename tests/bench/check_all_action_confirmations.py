"""Exercise all seven public action IDs through the SDK and production online solver."""

import argparse
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from tddesc_tools.public_run import supervise
from tests.bench.check_effect_comparisons import audit as audit_comparisons
from tests.bench.check_effect_confirmation import audit as audit_confirmations
from tests.bench.check_online import online_config
from tests.protocol_stub.server import GAME_ID, FaultStub


# Each seed is forced by the legal domain. During both repeats another action
# is also available. Only the SDK fixture knows when the domain will advance.
GAME = """import numpy as np
from arcengine import ARCBaseGame, GameAction, Level, Sprite

class Probe(ARCBaseGame):
    def __init__(self, seed=0):
        self.steps = 0
        image = np.full((64, 64), 8, dtype=np.int8)
        image[2:4, 1] = 3
        board = Sprite(image, name="board")
        super().__init__("ps00-00000001", [Level(sprites=[board])], available_actions=[1], seed=seed)

    def step(self):
        if self.action.id != GameAction.RESET:
            self.steps += 1
            pixels = self.current_level.get_sprites_by_name("board")[0].pixels
            pixels[:] = 8 + self.steps % 5
            phase = self.steps % 6
            width = 1 + min(phase, 6 - phase)
            pixels[2:4, 1:1+width] = 3
            current = min(7, 1 + self.steps // 3)
            self._available_actions = [current]
            if self.steps % 3:
                self._available_actions.append(1 + current % 7)
        self.complete_action()
"""


def run(output):
    root = Path(__file__).resolve().parents[2]
    output.mkdir(parents=True, exist_ok=False)
    public, config = output / "public", output / "agent.toml"
    with FaultStub(output / "sdk", "coordinates", game_source=GAME) as stub:
        online_config(config, root, stub.url, SimpleNamespace(public_id=GAME_ID),
                      budget="unlimited", collection=True, request_timeout=30)
        settings = config.read_text().replace(
            '[execution]', '[execution]\nmax_ordinary_actions = 21'
        )
        config.write_text(settings + '\n[planning]\nautonomous = true\nrelation_goals = true\n')
        assert supervise(root, config, public, native_docker=True) == 0
        wire = [r for r in stub.trace if r["path"].startswith("/api/cmd/ACTION")]
    shutil.copyfile(config, public / "agent.toml")
    groups = audit_confirmations(public)
    responses = audit_comparisons(public)
    events = [json.loads(p.read_bytes()) for p in sorted((public/"events").glob("*.json"))]
    ordinary = [e for e in events if e["action"]["id"]!=0]
    assert len(wire)==len(ordinary)==groups["ordinary_events"]==21
    assert {e["action"]["id"] for e in ordinary}==set(range(1,8))
    by_event = {e["event_id"]:(e,w) for e,w in zip(ordinary,wire,strict=True)}
    observed_repeats = 0
    for group in groups["groups"]:
        refs = [group["origin"],*group["confirmations"]]
        assert len(set(refs))==len(refs)
        observed_repeats += len(group["confirmations"])
        for ref in refs:
            event,request = by_event[ref]
            action=event["action"]
            assert action==group["action"] and request["path"]==f"/api/cmd/ACTION{action['id']}"
            assert request["http_status"]==200 and request["backend_executed"]
            if action["id"]==6:
                assert all(request["request"][k]==action[k] for k in ("x","y"))
    assert observed_repeats>0
    assert responses["counts"]["actions"]==len(wire)
    print(json.dumps({"groups": [g["action"] for g in groups["groups"]], "response_audit": responses}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())

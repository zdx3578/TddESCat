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
GAME = """from arcengine import ARCBaseGame, GameAction, Level

class Probe(ARCBaseGame):
    def __init__(self, seed=0):
        self.steps = 0
        super().__init__("ps00-00000001", [Level()], available_actions=[1], seed=seed)

    def step(self):
        if self.action.id != GameAction.RESET:
            self.steps += 1
            self.camera.background = (self.camera.background + 1) % 16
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
    groups = audit_confirmations(public, require_complete=True)
    responses = audit_comparisons(public)
    assert groups["ordinary_events"] == 21 and groups["completed_groups"] == 7
    assert len(wire) == 21 and responses["open_repeat"] is None
    for action_id, group in enumerate(groups["groups"], 1):
        assert group["action"]["id"] == action_id and group["status"] == "completed"
        sent = wire[3 * (action_id - 1):3 * action_id]
        for request in sent:
            assert request["path"] == f"/api/cmd/ACTION{action_id}"
            assert request["http_status"] == 200 and request["backend_executed"]
            if action_id == 6:
                assert all(request["request"][k] == group["action"][k] for k in ("x", "y"))
        assert len(set(group["confirmations"] + [group["origin"]])) == 3
    print(json.dumps({"groups": [g["action"] for g in groups["groups"]], "response_audit": responses}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output.resolve())

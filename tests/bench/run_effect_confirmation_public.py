"""Drive the actual Julia public recorder over loopback HTTP and audit raw bytes.

This is a protocol/dispatch fixture, not a game solver benchmark. It uses only
the Python standard library. It never opens debug endpoints or the remote game
server, and it does not fabricate command/event records on the solver's behalf.
"""

import argparse
import json
import socket
import subprocess
from contextlib import ExitStack
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from tests.bench.check_effect_confirmation import audit


MODES = ("click-once", "click-always", "transient", "terminal", "unavailable", "unknown-response")


class PublicLoopback:
    def __init__(self, mode):
        self.mode = mode
        self.count = 0
        self.trace = []
        self.game_id = "public-confirmation-" + mode
        self.guid = "session-" + mode
        self.frame = [[0 for _ in range(8)] for _ in range(8)]
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def response(self, action):
        mode = self.mode
        available = [6] if mode.startswith("click-") else [1, 2]
        state = "NOT_FINISHED"
        frames = None
        if action["id"]:
            self.count += 1
            if mode == "transient" and self.count == 1:
                middle = [row[:] for row in self.frame]
                middle[3][4] = 5
                frames = [[row[:] for row in self.frame], middle, [row[:] for row in self.frame]]
            elif self.count == 1 or mode == "click-always":
                self.frame[2][3] = self.count + 1
                self.frame[5][6] = self.count + 2
            if mode == "terminal" and self.count == 2:
                state = "GAME_OVER"
            elif mode == "unavailable" and self.count == 1:
                available = [2]
            elif mode == "unavailable" and self.count == 2 or self.count == 4:
                state = "WIN"
        reply = {"id": action["id"]}
        if action["id"] == 6:
            reply["data"] = {key: action[key] for key in ("x", "y")}
        return {
            "game_id": self.game_id, "guid": self.guid, "state": state,
            "levels_completed": 0, "win_levels": 1, "action_input": reply,
            "available_actions": available, "frame": frames or [[row[:] for row in self.frame]],
            "full_reset": False,
        }

    def handler(self):
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_):
                pass

            def do_GET(self):
                assert self.path == "/api/games", "non-public route"
                self.send_payload([{ "game_id": service.game_id }])

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                request = json.loads(raw)
                trace = {"path": self.path, "request": request, "request_sha256": sha256(raw).hexdigest(),
                         "cookie_seen": "confirmation_affinity=held" in self.headers.get("Cookie", "")}
                service.trace.append(trace)
                if self.path == "/api/scorecard/open":
                    payload = {"card_id": "card-" + service.mode}
                elif self.path == "/api/scorecard/close":
                    assert request["card_id"] == "card-" + service.mode
                    payload = {"closed": True}
                elif self.path == "/api/cmd/RESET":
                    assert request["game_id"] == service.game_id
                    payload = service.response({"id": 0})
                else:
                    assert self.path.startswith("/api/cmd/ACTION"), "non-public route"
                    assert request["game_id"] == service.game_id and request["guid"] == service.guid
                    action = {"id": int(self.path.rsplit("ACTION", 1)[1])}
                    if action["id"] == 6:
                        action.update(x=request["x"], y=request["y"])
                    payload = service.response(action)
                    if service.mode == "unknown-response" and service.count == 2:
                        trace["executed_without_response"] = True
                        self.connection.shutdown(socket.SHUT_RDWR)
                        self.connection.close()
                        self.close_connection = True
                        return
                self.send_payload(payload, trace=trace)

            def send_payload(self, payload, trace=None):
                raw = json.dumps(payload, separators=(",", ":")).encode()
                if trace is not None:
                    trace["response_sha256"] = sha256(raw).hexdigest()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Set-Cookie", "confirmation_affinity=held; Path=/; HttpOnly")
                self.end_headers()
                self.wfile.write(raw)

        return Handler


def run(args):
    root = Path(__file__).resolve().parents[2]
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    with ExitStack() as stack:
        services = [stack.enter_context(PublicLoopback(mode)) for mode in MODES]
        cases = []
        for service in services:
            case_root = output / service.mode
            case_root.mkdir()
            config = case_root / "run.toml"
            config.write_text(
                'schema_version = 2\nrun_name = "public-confirmation"\nrun_root = "runs"\n'
                '[environment]\ncompetition_mode = false\ngame_selection = "explicit"\n'
                f'base_url = "{service.url}"\ngame_id = "{service.game_id}"\n'
                'connect_timeout_seconds = 5\nrequest_timeout_seconds = 5\n'
                '[execution]\nmax_public_commands = "unlimited"\none_inflight_per_guid = true\n'
                'post_retry = false\nredirect = false\nmemory_enforcement = "cooperative"\n',
                encoding="utf-8",
            )
            cases.append({"mode": service.mode, "game_id": service.game_id,
                          "config": str(config), "public": str(case_root / "public")})
        spec = output / "cases.json"
        spec.write_text(json.dumps(cases, indent=2), encoding="utf-8")
        command = [str(args.julia.resolve()), "--startup-file=no", f"--project={args.runtime_project.resolve()}",
                   str(root / "tests/julia/public_effect_confirmation.jl"), str(spec), str(args.depot.resolve())]
        execution = subprocess.run(command, cwd=root, text=True, capture_output=True, timeout=args.timeout_seconds)
        (output / "julia.stdout.txt").write_text(execution.stdout, encoding="utf-8")
        (output / "julia.stderr.txt").write_text(execution.stderr, encoding="utf-8")
        for service in services:
            (output / service.mode / "http-trace.json").write_text(json.dumps(service.trace, indent=2), encoding="utf-8")
        if execution.returncode:
            raise RuntimeError(f"Julia public integration failed ({execution.returncode}):\n{execution.stdout}\n{execution.stderr}")
        results = []
        for service, case in zip(services, cases):
            public = Path(case["public"])
            result = audit(public, require_complete=service.mode != "unknown-response")
            commands = [json.loads(path.read_bytes()) for path in sorted((public / "commands").glob("*.json"))]
            assert len(commands) == len(service.trace), "recorder/server command count differs"
            for command, wire in zip(commands, service.trace):
                assert command["path"] == wire["path"]
                assert command["request_sha256"] == wire["request_sha256"]
                if "response_sha256" in wire:
                    assert command["response_blob"] == wire["response_sha256"]
                    assert sha256((public / "blobs" / command["response_blob"]).read_bytes()).hexdigest() == wire["response_sha256"]
            assert all(row["cookie_seen"] for row in service.trace[1:]), "cookie session was not preserved"
            if service.mode == "unknown-response":
                assert service.count == 2 and result["ordinary_events"] == 1
                assert result["groups"][0]["status"] == "outcome_unknown"
                assert commands[-1]["completion"] == "outcome_unknown"
            elif service.mode in ("click-once", "click-always", "transient"):
                assert result["ordinary_events"] == 4
                repeats = len(result["groups"][0]["confirmations"])
                assert repeats == {"transient": 1, "click-once": 2, "click-always": 3}[service.mode]
            results.append({"mode": service.mode, "wire_commands": len(commands),
                            "actual_actions_executed": service.count, "audit": result})
        summary = {"scope": "local_public_http_dispatch_and_recovery", "no_remote_game_access": True,
                   "production_transport": True, "production_collector": True,
                   "independent_raw_receipt_audit": True, "cases": results}
        (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--julia", type=Path, required=True)
    parser.add_argument("--runtime-project", type=Path, required=True)
    parser.add_argument("--depot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout-seconds", type=float, default=600)
    print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

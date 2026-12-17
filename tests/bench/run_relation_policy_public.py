"""Run the five synthetic relation policy tests over native loopback HTTP.

Start with PYTHONPATH=python/src python -m tests.bench.run_relation_policy_public
--output PATH. No original Public25 game or formal run receipt is involved.
"""

import argparse
import fcntl
import json
import subprocess
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from threading import Thread
from time import monotonic, sleep
from types import SimpleNamespace

from arc_agi import Arcade, OperationMode
from arc_agi.server import create_app
from werkzeug.serving import make_server

from tddesc_tools.contracts import Contracts
from tddesc_tools.public_run import atomic_json
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tddesc_tools.stitch import build_identity, frozen_search_job, verified_search_exit
from tddesc_tools.toolchain import REPOSITORY
from tests.bench.check_online import online_config
from tests.bench.check_unified_relations import FIXTURE, OUTCOME_POLICY_MODES, verify


@contextmanager
def loopback(case, mode, game):
    games = case / "game"
    games.mkdir()
    fixture = "outcome-policy" if mode == "outcome-distractor-policy" else mode
    (games / "fixture.py").write_text(f"MODE = {fixture!r}\nGAME = {game!r}\n{FIXTURE}")
    atomic_json(games / "metadata.json", dict(game_id=game, class_name="Fixture"))
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(games),
                    recordings_dir=str(case / "recordings"))
    app, _ = create_app(arcade)
    server = make_server("127.0.0.1", 0, app)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def learn(public, job, binary, engine, policy_sha):
    contracts = Contracts(REPOSITORY / "protocol")
    frozen = frozen_search_job(public, job / "input", contracts)
    manifest, _, refs, _ = frozen
    assert manifest["job_id"] == job.name
    assert refs["binary"] == engine["binary_sha256"] and refs["policy"] == policy_sha
    output = job / "output"
    output.mkdir()
    with (job / "worker.log").open("xb") as log:
        command = [binary, "--manifest", job / "input/manifest.json", "--output", output]
        code = subprocess.run(command, cwd=public, stdout=log, stderr=subprocess.STDOUT, timeout=120).returncode
    assert code == verified_search_exit(public, output, frozen, contracts)[0] == 0
    atomic_json(job / "worker-status.json",
                dict(code=code, binary_sha256=engine["binary_sha256"], policy_sha256=policy_sha))


def run_case(case):
    mode = case.name
    runtime = runtime_paths(REPOSITORY)
    public = case / "public"
    public.mkdir(parents=True)
    binary = REPOSITORY / "target/release/tddesc-stitch"
    engine = build_identity(REPOSITORY, binary)
    policy_sha = sha256((REPOSITORY / "config/stitch.toml").read_bytes()).hexdigest()
    atomic_json(public / "supervision.json",
                dict(scope="synthetic_http_test", mode=mode, engine_identity=engine, policy_sha256=policy_sha))
    number = 1 + OUTCOME_POLICY_MODES.index(mode)
    game = f"u{number:03}-{number:08x}"
    config = public / "agent.toml"
    name = "multi_preparation_public.jl" if mode == "multi-preparation-policy" else "outcome_policy_public.jl"
    script = Path(__file__).resolve().parents[1] / "julia" / name
    cmd = julia_command(REPOSITORY, runtime, script, config, mode, public, REPOSITORY)
    cmd[1:1] = ["--compiled-modules=existing", "-O0"]
    with loopback(case, mode, game) as url:
        online_config(config, REPOSITORY, url, SimpleNamespace(public_id=game), planning=True,
                      budget="unlimited", sequences=True, batch=8, background_search=True,
                      connect_timeout=15.0, request_timeout=60.0)
        with config.open("a") as f:
            f.write("autonomous = true\nrelation_goals = true\n")
        with (public / "supervisor.lock").open("xb") as lock, (case / "solver.log").open("xb") as log:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with subprocess.Popen(cmd, cwd=public, env=julia_environment(runtime),
                                  stdout=log, stderr=subprocess.STDOUT) as proc:
                deadline = monotonic() + 600
                try:
                    while proc.poll() is None:
                        if monotonic() > deadline:
                            raise TimeoutError(f"HTTP fixture timed out in {case}")
                        for manifest in public.glob("learning/job-*/input/manifest.json"):
                            job = manifest.parents[1]
                            if not (job / "worker-status.json").exists():
                                learn(public, job, binary, engine, policy_sha)
                        sleep(0.1)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                if proc.returncode:
                    raise RuntimeError(f"Julia fixture failed, see {log.name}")
    result = verify(mode, public)
    atomic_json(case / "verified.json", result)
    return mode, result


def main():
    if not __debug__:
        raise RuntimeError("Python assertions are required to verify public receipts")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, choices=range(1, len(OUTCOME_POLICY_MODES) + 1), default=1)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        results = dict(pool.map(run_case, (output / mode for mode in OUTCOME_POLICY_MODES)))
    atomic_json(output / "verified.json", results)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

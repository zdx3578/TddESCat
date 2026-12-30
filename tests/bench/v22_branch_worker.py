"""Keep discovery, repair and revocation distinct from the original producer."""
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns
import json
import subprocess

from scripts.v21_capture_identity import ROOT
from scripts.v22_operational import require
from tests.bench.v22_ordered_panel import encode
from tddesc_tools.run import julia_command, julia_environment, runtime_paths


@contextmanager
def worker(output):
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT, runtime, "-O0", str(Path(__file__).with_name("v22_branch_transfer.jl")))
    (output/"worker-launch.json").write_text(encode(command)+"\n")
    workload = Counter()
    with (output/"worker.log").open("xb") as log, subprocess.Popen(
            command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=log, env=julia_environment(runtime)) as proc:
        with proc.stdin as send:
            def submit(request):
                start = perf_counter_ns()
                raw = encode(request).encode()+b"\n"
                send.write(raw)
                send.flush()
                line = proc.stdout.readline()
                require(line, "missing native branch operation")
                result = json.loads(line)
                key = request["op"]
                workload[key+"_ns"] += perf_counter_ns()-start
                workload[key+"_count"] += 1
                workload[key+"_sent"] += len(raw)
                workload[key+"_received"] += len(line)
                return result
            yield submit
        require(not proc.stdout.read() and proc.wait()==0, "unresolved native branch transaction")
    (output/"worker-cost.json").write_text(encode(workload)+"\n")

"""Check allocation and scheduling without opening a game or requiring 27 physical CPUs."""

import importlib.util
import json
import os
import subprocess
import sys
import signal
import time
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

source = Path(__file__).with_name("parallel-public25.py")
spec = importlib.util.spec_from_file_location("parallel_public25", source)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def await_record(path):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if path.is_file():
            return runner.read(path)
        time.sleep(0.01)
    raise AssertionError(f"Timed out waiting for {path}")


def verify_native_processes():
    native = runner.native_dispatch
    helper = Path(native.__file__)
    cpu = min(os.sched_getaffinity(0))
    body = (
        "import json, os, pathlib, subprocess, sys, time\n"
        "p = pathlib.Path(sys.argv[1])\n"
        "with (p/'visits').open('a') as visits: visits.write('ran\\n')\n"
        "other = subprocess.check_output([sys.executable,'-I','-c','import os; print(sorted(os.sched_getaffinity(0)))'])\n"
        "(p/'observation.tmp').write_text(json.dumps(dict(pid=os.getpid(), cpus=sorted(os.sched_getaffinity(0)), "
        "child_cpus=json.loads(other), launch=os.environ['TDDESC_PUBLIC25_LAUNCH_ID'])))\n"
        "(p/'observation.tmp').rename(p/'observation.json')\n"
        "deadline=time.monotonic()+7\n"
        "while not (p/'release').exists() and time.monotonic()<deadline: time.sleep(0.01)\n"
        "sys.exit(7)"
    )
    for crash in (False, True):
        with tempfile.TemporaryDirectory() as tmp:
            grade = Path(tmp)
            command = [sys.executable,"-I","-B","-c",body,str(grade)]
            intent, first = native.reserve(grade, command, cpu, grade)
            assert first
            monitor = native.launch(grade, intent, helper)
            try:
                actual = await_record(grade/"observation.json")
                owner = await_record(grade/"native-monitor.json")["process"]
                worker = await_record(grade/"native-worker.json")["process"]
                assert actual == dict(pid=worker["pid"], cpus=[cpu], child_cpus=[cpu], launch=intent["launch_id"])
                assert owner["pid"] == monitor.pid and owner["boot_id"] == worker["boot_id"]
                assert native.is_instance(worker,native.generation(worker["pid"])) and owner["cpus"] == worker["cpus"] == [cpu]
                assert not native.is_instance(dict(worker,start_ticks=worker["start_ticks"]+1),native.generation(worker["pid"]))
                assert not native.is_instance(dict(worker,boot_id="other-boot"),native.generation(worker["pid"]))
                again, second = native.reserve(grade, command, cpu, grade)
                assert not second and again==intent
                with native.launch(grade, again, helper) as duplicate:
                    assert duplicate.wait(timeout=5)==0
                if crash:
                    monitor.kill()
                    monitor.wait(timeout=5)
                assert native.reconcile(grade, intent, 0) is None
            finally:
                (grade/"release").touch()
                monitor.wait(timeout=10)
            deadline=time.monotonic()+5
            result=None
            while not result and time.monotonic()<deadline:
                result=native.reconcile(grade,intent,0)
                if not result:
                    time.sleep(0.01)
            assert (grade/"visits").read_text().splitlines()==["ran"]
            print(json.dumps(dict(crashed_monitor=crash, monitor=owner, worker=worker, exit=result), sort_keys=True))
            if crash:
                assert result["status"]=="EXIT_UNOBSERVED" and result["worker_exit"] is None
            else:
                assert result["status"]=="EXITED" and result["worker_exit"]==7 and result["signal"] is None
                assert result["worker"]==worker and result["waited_user_cpu_seconds"]>=0 and result["waited_system_cpu_seconds"]>=0
    with tempfile.TemporaryDirectory() as tmp:
        grade=Path(tmp)
        intent,_=native.reserve(grade,[sys.executable,"-I","-c","import os, signal; os.kill(os.getpid(),signal.SIGTERM)"],cpu,grade)
        with native.launch(grade,intent,helper) as monitor:
            assert monitor.wait(timeout=5)==0
        outcome=native.reconcile(grade,intent,0)
        assert outcome["worker_exit"]==-signal.SIGTERM and outcome["signal"]==signal.SIGTERM
    with tempfile.TemporaryDirectory() as tmp:
        grade=Path(tmp)
        intent,_=native.reserve(grade,[sys.executable,"-I","-c","raise SystemExit(3)"],cpu,grade)
        outcome=native.reconcile(grade,intent,0)
        with native.launch(grade,intent,helper) as late:
            assert late.wait(timeout=5)==0
        assert outcome["status"]=="EXIT_UNOBSERVED" and not (grade/"native-worker.json").exists()
    with tempfile.TemporaryDirectory() as tmp:
        grade = Path(tmp)
        command = [sys.executable, "-I", "-B", "-c", body, str(grade)]
        coordinator = (
            "import json,os,sys; from pathlib import Path; f,p,c,a=sys.argv[1:]; "
            "sys.path.insert(0,str(Path(f).parent)); import native_dispatch as n; "
            "d=Path(p); intent,first=n.reserve(d,json.loads(a),int(c),d); assert first; "
            "n.launch(d,intent,Path(f)); os._exit(0)")
        subprocess.run([sys.executable,"-I","-B","-c",coordinator,str(helper),str(grade),str(cpu),json.dumps(command)],check=True)
        try:
            await_record(grade/"observation.json")
            intent, again = native.reserve(grade,command,cpu,grade)
            assert not again and native.reconcile(grade,intent,0) is None
        finally:
            (grade/"release").touch()
        outcome=await_record(grade/"native-exit.json")
        assert outcome["status"]=="EXITED" and outcome["worker_exit"]==7 and (grade/"visits").read_text().splitlines()==["ran"]
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp)
        runner.write(archive/"plan.json",{"arms":{},"runner_sha256":"archived-service"})
        original=(archive/"plan.json").read_bytes()
        outcome=subprocess.run([sys.executable,"-I","-B",source,"run","--candidate","0"*40,
                                "--baseline","0"*40,"--bundle",archive,"--output",archive],text=True,capture_output=True)
        assert outcome.returncode and "Archived service campaigns are read-only" in outcome.stderr
        assert set(archive.iterdir())=={archive/"plan.json"} and (archive/"plan.json").read_bytes()==original
    print("PASS native taskset, descendant affinity, process generations, exit code/CPU/signal, crash and one dispatch")


def verify_dispatch():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        arms = {
            arm: {"game_ids": games, "root": tmp, "commit": arm}
            for arm, games in (
                (
                    "candidate",
                    [*runner.PAIR, *[f"g{i:03d}-aaaaaaaa" for i in range(23)]],
                ),
                ("baseline", list(runner.PAIR)),
            )
        }
        assigned = runner.cpu_assignment(arms, range(32))
        assert list(assigned.values()) == list(range(5, 32))
        try:
            runner.cpu_assignment(arms, range(24))
        except RuntimeError:
            pass
        else:
            raise AssertionError("A 24-CPU allocation accepted 27 distinct assignments")
        helper_sha = runner.file_sha(Path(runner.native_dispatch.__file__))
        plan = {"arms":arms, "runner_sha256":"fixture", "runner_path":str(source),
                "native_dispatch_sha256":helper_sha, "cpu_assignment":assigned}
        jobs = {}
        for arm, pin in arms.items():
            runner.write(
                root / arm / "manifest.json",
                {
                    **pin,
                    "runner_sha256": "fixture",
                    "native_dispatch_sha256":helper_sha,
                    "online_runtime": {"enabled": True, "compiled": True},
                    "compute": {"capabilities": {"test": True}},
                    "qualified_at": 3,
                },
            )
            for g in pin["game_ids"]:
                (root / arm / g / "grade").mkdir(parents=True)
            jobs[arm] = {
                "state": "PREPARING",
                "process": SimpleNamespace(poll=lambda: 0),
            }
        fake_api = SimpleNamespace(
            atomic_json=runner.write, game_verdict=lambda row:"BLOCKED" if not row.get("verified") else "NOT_WON",
            campaign_report=lambda games, rows: {"finished": len(rows)},
        )
        received = {}

        def launch(grade, intent, helper):
            arm, g = intent["command"]
            key = f"{arm}/{g}"
            assert intent["assigned_cpu"]==assigned[key] and key not in received
            assert helper==source.with_name("native_dispatch.py") and grade==root/key/"grade"
            assert intent==runner.read(grade/"native-intent.json")
            received[key]=intent
            if len(received)==27:
                for selected, reservation in received.items():
                    destination=root/selected/"grade"
                    runner.write(destination/"runner-result.json", dict(game_id=selected.split("/")[1],
                                 verified=True,verdict="NOT_WON",launch_id=reservation["launch_id"]))
                    runner.native_dispatch.terminal(destination,reservation,"EXITED",worker_exit=0)
            return None

        count = 0

        def poll(_):
            nonlocal count
            count += 1
            assert count < 4, "The outer coordinator is waiting for SDK starts"

        with (
            patch.object(runner, "api_for", return_value=fake_api),
            patch.object(
                runner,
                "room",
                return_value={
                    "memory_available_gib": 92,
                    "disk_available_gib": 190,
                    "vcpus": 32,
                    "load1": 4,
                },
            ),
            patch.object(runner.native_dispatch, "launch", side_effect=launch) as spawned,
            patch.object(
                runner,
                "child_command",
                side_effect=lambda a, rev, bu, out, mode, g: [a, g],
            ),
            patch.object(runner.time, "sleep", side_effect=poll),
        ):
            runner.launch_slots(root)
            assert (
                runner.schedule(SimpleNamespace(output=root, bundle=root), plan, jobs)
                == 0
            )
            (root/"launcher.json").unlink()
            assert runner.schedule(SimpleNamespace(output=root,bundle=root),plan,jobs)==0
            assert spawned.call_count==27
            recovered=runner.read(root/"launcher.json")
            assert recovered["status"]=="CLOSED" and set(recovered["attempts"].values())=={1}
        assert (
            len(received) == 27
            and sum(k.startswith("candidate/") for k in received) == 25
        )
        print(
            "PASS coordinator reserved 25 candidate and 2 baseline slots before any readiness or completion; zero SDK calls"
        )
        print(
            "PASS host CPUs 5 through 29 assigned to candidate, 30 and 31 to baseline"
        )


if __name__ == "__main__":
    if not sys.argv[1:]:
        verify_native_processes()
        verify_dispatch()
    else:
        raise SystemExit("usage: test-parallel-public25.py ")

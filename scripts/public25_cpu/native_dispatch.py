"""Record and run one CPU-bound native case across coordinator restarts."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time
from uuid import uuid4


def read(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None


def publish(path, value):
    """Atomically claim a path with a complete, durable record. Never overwrite it."""
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as stream:
        pending = Path(stream.name)
        try:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
            try:
                os.link(pending, path)
            except FileExistsError:
                return False
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            return True
        finally:
            pending.unlink(missing_ok=True)


def generation(pid, proc=Path("/proc")):
    if type(pid) is not int or pid < 1:
        return None
    try:
        text = (proc / str(pid) / "stat").read_text()
        head, _, tail = text.rpartition(")")
        fields = tail.split()
        if int(head.partition("(")[0]) != pid:
            return None
        return dict(pid=pid, boot_id=(proc / "sys/kernel/random/boot_id").read_text().strip(),
                    start_ticks=int(fields[19]), ppid=int(fields[1]), state=fields[0])
    except (OSError, ValueError, IndexError):
        return None


def is_instance(saved, observed):
    return bool(saved and observed and observed["state"] not in ("Z", "X") and
                all(observed[k] == saved.get(k) for k in ("pid", "boot_id", "start_ticks")))


def lineage(pid, proc=Path("/proc"), lookup=generation):
    chain, seen = [], set()
    while pid > 0 and pid not in seen:
        seen.add(pid)
        ancestor = lookup(pid, proc)
        if not ancestor or (chain and (ancestor["boot_id"] != chain[-1]["boot_id"]
                                       or ancestor["start_ticks"] > chain[-1]["start_ticks"])):
            break
        chain.append(ancestor)
        pid = ancestor["ppid"]
    return chain


def sample(pid):
    result = generation(pid)
    if result is None:
        raise ProcessLookupError(f"Cannot identify native process {pid}")
    result["cpus"] = sorted(os.sched_getaffinity(pid))
    return result


@contextmanager
def lease(grade):
    # The worker also inherits this open file description, so the coordinator
    # cannot close the case while the worker outlives its monitor.
    with (grade / "native-dispatch.lock").open("ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield None
        else:
            yield lock


def receipt(grade, name, intent):
    record = read(grade / name)
    if record is not None and record["launch_id"] != intent["launch_id"]:
        raise ValueError(f"Dispatch generation differs in {grade / name}")
    return record


def records(grade, launch, proc=Path("/proc")):
    """Read the recorded generation and check it against this host without changing the campaign."""
    try:
        intent = read(grade / "native-intent.json")
        if not intent:
            return {"status":"UNSUBMITTED" if not launch else "MISSING_INTENT"}
        if launch and any(intent[k] != launch.get(k) for k in intent):
            raise ValueError("Launcher and durable intent differ")
        monitor = receipt(grade, "native-monitor.json", intent)
        worker = receipt(grade, "native-worker.json", intent)
        done = receipt(grade, "native-exit.json", intent)
        saved = (worker or {}).get("process", {})
        live = is_instance(saved, generation(saved.get("pid"), proc))
        return dict(launch_id=intent["launch_id"], assigned_cpu=intent["assigned_cpu"], monitor=monitor, worker=worker,
                    worker_live=live and not done, exit=done, status=done["status"] if done else "RUNNING" if live else "RESERVED")
    except (KeyError, ValueError, TypeError, OSError) as exc:
        return {"status":"UNVERIFIED", "error":str(exc)}


def reserve(grade, command, cpu, cwd):
    intent = dict(execution_mode="native_host", launch_id=uuid4().hex, time=time.time(),
                  command=list(map(str, command)), assigned_cpu=cpu, cwd=str(cwd))
    path = grade / "native-intent.json"
    if publish(path, intent):
        return intent, True
    current = read(path)
    if any(current[k] != intent[k] for k in ("command", "assigned_cpu", "cwd", "execution_mode")):
        raise ValueError(f"Different dispatch already owns {grade}")
    return current, False


def terminal(grade, intent, status, **fields):
    publish(grade / "native-exit.json", dict(launch_id=intent["launch_id"], status=status, finished=time.time(), **fields))
    return receipt(grade, "native-exit.json", intent)


def launch(grade, intent, helper):
    command = ["/usr/bin/taskset", "--cpu-list", str(intent["assigned_cpu"]), sys.executable,
               "-I", "-B", "-u", str(helper), str(grade), intent["launch_id"]]
    try:
        with (grade / "runner.log").open("ab") as log:
            return subprocess.Popen(command, cwd=intent["cwd"], stdin=subprocess.DEVNULL, stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as exc:
        terminal(grade, intent, "LAUNCH_FAILED", worker_exit=None, error=str(exc))
        return None


def reconcile(grade, intent, grace):
    done = receipt(grade, "native-exit.json", intent)
    if done:
        return done
    monitor = receipt(grade, "native-monitor.json", intent)
    if not monitor and time.time() - intent["time"] < grace:
        return None
    with lease(grade) as lock:
        if lock is None:
            return None
        # This also fences a delayed monitor for an orphaned pre-spawn intent.
        done = receipt(grade, "native-exit.json", intent)
        if done:
            return done
        return terminal(grade, intent, "EXIT_UNOBSERVED", worker_exit=None,
                        error="No live owner or authenticated worker exit for this dispatch")


def supervise(grade, launch_id):
    intent = read(grade / "native-intent.json")
    if not intent or intent["launch_id"] != launch_id or intent["execution_mode"] != "native_host":
        raise ValueError("Unrecognized native dispatch")
    with lease(grade) as lock:
        if lock is None or receipt(grade, "native-exit.json", intent):
            return 0
        monitor = sample(os.getpid())
        if not publish(grade / "native-monitor.json", dict(launch_id=launch_id, process=monitor, started=time.time())):
            return 0
        if monitor["cpus"] != [intent["assigned_cpu"]]:
            terminal(grade, intent, "LAUNCH_FAILED", worker_exit=None, error="Monitor CPU affinity differs")
            return 1
        started = time.monotonic()
        try:
            worker = subprocess.Popen(intent["command"], cwd=intent["cwd"], pass_fds=(lock.fileno(),),
                                      env={**os.environ, "TDDESC_PUBLIC25_LAUNCH_ID":launch_id})
        except OSError as exc:
            terminal(grade, intent, "LAUNCH_FAILED", worker_exit=None, error=str(exc))
            return 1
        # Even an immediately exited child keeps its process generation until wait().
        with worker:
            actor = sample(worker.pid)
            publish(grade / "native-worker.json", dict(launch_id=launch_id, process=actor, started=time.time()))
            code = worker.wait()
        usage = resource.getrusage(resource.RUSAGE_CHILDREN)
        terminal(grade, intent, "EXITED", worker_exit=code, signal=-code if code < 0 else None, worker=actor,
                 monitor=monitor, elapsed_seconds=time.monotonic()-started,
                 waited_user_cpu_seconds=usage.ru_utime, waited_system_cpu_seconds=usage.ru_stime)
        return 0


if __name__ == "__main__":
    raise SystemExit(supervise(Path(sys.argv[1]), sys.argv[2]))

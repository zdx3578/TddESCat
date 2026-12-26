"""Host process credentials and measured access to official public games."""

import fcntl
import json
import os
import pwd
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4
from urllib.parse import urlsplit

from .toolchain import julia_depot_path, native_python_path, runtime_config


class NativeAccessUnavailable(RuntimeError):
    """The explicitly configured host accounts or resources are not provisioned."""


class NativeAccessViolation(RuntimeError):
    """The actual host credentials or accessible data violate the public boundary."""


class EnvironmentStartupError(RuntimeError):
    def __init__(self, log, exit_code):
        self.exit_code = exit_code
        self.reason = "startup_deadline" if exit_code is None else "server_exit"
        super().__init__(f"Official HTTP server {self.reason}; see {log}")


def absolute(path):
    value = Path(path)
    if not value.is_absolute():
        raise NativeAccessViolation(f"Expected an absolute host path: {value}")
    return value.resolve()


def host_policy(runtime):
    settings = runtime.get("host_access")
    if settings is None or settings == {"mode": "current_user"}:
        user = pwd.getpwuid(os.geteuid())
        account = {"name": user.pw_name, "uid": os.geteuid(), "gid": os.getegid(),
                   "groups": sorted(os.getgroups()), "home": user.pw_dir}
        return {"mode": "current_user", "solver": account, "service": account,
                "public_root": None, "private_paths": []}
    if not isinstance(settings, dict) or not all(settings.get(key) for key in
            ("solver_user", "service_user", "public_root", "private_paths")):
        raise NativeAccessUnavailable("Configure host_access.solver_user, service_user, public_root and private_paths")
    accounts = {}
    for role in ("solver", "service"):
        name = settings[role + "_user"]
        try:
            entry = pwd.getpwnam(name)
        except (KeyError, TypeError) as exc:
            raise NativeAccessUnavailable(f"Missing configured host {role} account: {name}") from exc
        groups = sorted(set(os.getgrouplist(name, entry.pw_gid)))
        if min(entry.pw_uid, entry.pw_gid, *groups) <= 0:
            raise NativeAccessViolation(f"The {role} account must be unprivileged")
        accounts[role] = {"name": name, "uid": entry.pw_uid, "gid": entry.pw_gid,
                          "groups": groups, "home": entry.pw_dir}
    if accounts["service"]["uid"] == accounts["solver"]["uid"]:
        raise NativeAccessViolation("The service and solver require different host accounts")
    private = settings["private_paths"]
    if not isinstance(private, list) or any(not isinstance(item, str) for item in private):
        raise NativeAccessViolation("host_access.private_paths must list absolute host paths")
    public = absolute(settings["public_root"])
    private = sorted({str(absolute(path)) for path in private})
    if not public.is_dir() or not all(Path(path).exists() for path in private):
        raise NativeAccessUnavailable("A configured public or private host root is missing")
    return {**accounts, "public_root": str(public), "private_paths": private}


def host_public(runtime, path):
    policy = host_policy(runtime)
    path = absolute(path)
    if policy["public_root"] is not None and not path.is_relative_to(policy["public_root"]):
        raise NativeAccessViolation(f"Run directory is outside host_access.public_root: {path}")
    return path


def action_category_environment():
    keys = ("TDDE_ACTION_CAP_GAP", "TDDE_ACTION_CAP_ROOTS")
    if not any(key in os.environ for key in keys):
        return {}
    binary, packages = (os.environ.get(key, "") for key in keys)
    roots = packages.split(";")
    if (not Path(binary).is_absolute() or not Path(binary).is_file() or not os.access(binary, os.X_OK)
            or not all(Path(r).is_absolute() and Path(r).is_dir() for r in roots)):
        raise NativeAccessUnavailable("Missing native action GAP executable or package roots")
    return dict(zip(keys, (binary, packages)))


def role_environment(runtime, role):
    policy = host_policy(runtime)
    account = policy[role]
    env = {"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin", "HOME": account["home"],
           "USER": account["name"], "LOGNAME": account["name"], "PYTHONDONTWRITEBYTECODE": "1",
           "XDG_RUNTIME_DIR": f"/run/user/{account['uid']}"}
    if role == "solver":
        env["JULIA_LOAD_PATH"] = "@:@stdlib"
        # The default host process uses the same writable cache as prepare_online.jl.
        writable = None if policy.get("mode") == "current_user" else Path(account["home"]) / ".julia"
        env["JULIA_DEPOT_PATH"] = julia_depot_path(runtime, writable)
        # The optional finite-diagram service belongs only to the native
        # solver. No inherited search path or general environment passthrough.
        backend = action_category_environment()
        if backend and policy.get("mode") != "current_user":
            raise NativeAccessViolation("Native action category requires the current-user launch profile")
        env.update(backend)
    return env


def credential_options(runtime, role):
    policy = host_policy(runtime)
    if policy.get("mode") == "current_user":
        return {}
    account = policy[role]
    if not hasattr(os, "getresuid") or not hasattr(os, "getresgid"):
        raise NativeAccessUnavailable("The separate-account profile requires native credential verification")
    if os.geteuid() == 0:
        return {"user": account["uid"], "group": account["gid"], "extra_groups": account["groups"]}
    if (os.getresuid() != (account["uid"],) * 3 or os.getresgid() != (account["gid"],) * 3
            or sorted(os.getgroups()) != account["groups"]):
        raise NativeAccessUnavailable(f"Current host process cannot start the configured {role} account")
    return {}


def role_command(runtime, role, operation, args):
    account = host_policy(runtime)[role]
    python = native_python_path(runtime["python"]["executable"])
    return [str(python), "-I", "-B", "-S", str(Path(__file__).with_name("native_child.py")),
            str(account["uid"]), str(account["gid"]), json.dumps(account["groups"]), "022" if role == "solver" else "077",
            operation, *map(str, args)]


def native_process(runtime, role, command, *, memory=None, **options):
    if host_policy(runtime).get("mode") == "current_user":
        args = list(command)
        if memory is not None:
            if type(memory) is not int or memory <= 0:
                raise ValueError("Invalid per-process address-space limit")
            if not os.access("/usr/bin/prlimit", os.X_OK):
                raise NativeAccessUnavailable("Native address-space enforcement requires /usr/bin/prlimit")
            args = ["/usr/bin/prlimit", f"--as={memory}:{memory}", "--", *args]
    else:
        args = role_command(runtime, role, "exec", ["none" if memory is None else memory, *command])
    return subprocess.Popen(args, env=role_environment(runtime, role), **credential_options(runtime, role),
                            start_new_session=True, **options)


def optional_time(output=None):
    executable = shutil.which("time", path="/usr/bin:/bin")
    if executable is None or sys.platform == "darwin":
        return [sys.executable, "-I", "-S", str(Path(__file__).with_name("native_usage.py")),
                *([str(output)] if output is not None else ["-"])]
    return [executable, "-v", *(["-o", str(output)] if output is not None else []), "--"]


def stop_native_process(process):
    # A launcher may have exited before workers in its process group.
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        process.wait()
        return
    deadline = monotonic() + 3
    while monotonic() < deadline:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            break
        sleep(0.05)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait()


def prepare_native_case(root, runtime, case):
    """Create new role-owned run directories without changing existing permissions."""
    policy = host_policy(runtime)
    case = host_public(runtime, case)
    case.mkdir(mode=0o755, parents=True, exist_ok=True)
    if policy.get("mode") == "current_user":
        for name in ("public", "private", "grade"):
            directory = case / name
            if directory.is_symlink():
                raise NativeAccessViolation(f"Unexpected symlink in native run: {directory}")
            directory.mkdir(mode=0o700, exist_ok=True)
        return case
    # Test the coordinator-owned case path before opening anything under it.
    private = _checked_paths(policy["private_paths"])
    request = {"private": private, "public": None, "trusted": [str(case)],
               "protected_names": list(map(str, (case, *case.parents)))}
    probe = subprocess.run(role_command(runtime, "solver", "inspect", []), input=json.dumps(request),
                           env=role_environment(runtime, "solver"), **credential_options(runtime, "solver"),
                           cwd="/", capture_output=True, text=True, timeout=10)
    if probe.returncode:
        raise NativeAccessUnavailable("Unable to verify native case ownership")
    measured = json.loads(probe.stdout)
    if not all(measured["trusted_read_only"].values()) or not all(measured["protected_names"].values()):
        raise NativeAccessViolation(f"The solver can replace the coordinator's case directory: {case}")
    with (case / ".native-layout.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for name, role in (("public", "solver"), ("private", "service"), ("grade", None)):
            target = case / name
            if target.is_symlink() or target.exists() and not target.is_dir():
                raise NativeAccessViolation(f"Unexpected native case directory: {target}")
            if target.is_dir():
                continue
            if role is None:
                target.mkdir(mode=0o700)
                continue
            account = policy[role]
            staging = absolute(runtime["host_access"].get(role + "_staging", account["home"]))
            if not staging.is_dir() or staging.stat().st_dev != case.stat().st_dev or staging.stat().st_uid != account["uid"]:
                raise NativeAccessUnavailable(f"Configure a preprovisioned {role}_staging directory on the native run filesystem")
            # mktemp creates a fresh 0700 directory as the actual role. The trusted
            # coordinator transfers only this new object into the new run, without chown.
            cmd = ["/usr/bin/mktemp", "-d", "--", str(staging / ".tddesc-run-XXXXXXXXXX")]
            proc = subprocess.run(role_command(runtime, role, "exec", ["none", *cmd]),
                                  env=role_environment(runtime, role), **credential_options(runtime, role),
                                  cwd="/", check=False, capture_output=True, text=True, timeout=8)
            if proc.returncode:
                raise NativeAccessUnavailable(f"The configured {role} cannot create new run data under {staging}")
            fresh = Path(proc.stdout.strip())
            if fresh.parent != staging or not fresh.name.startswith(".tddesc-run-") or fresh.is_symlink():
                raise NativeAccessViolation("Unexpected native staging result")
            try:
                os.rename(fresh, target)
                if not target.is_dir() or target.is_symlink() or target.stat().st_uid != account["uid"]:
                    raise NativeAccessViolation("Native run directory owner changed during creation")
            finally:
                if fresh.exists() and not fresh.is_symlink():
                    fresh.rmdir()
    _inspect(root, runtime, case / "public", (case / "private", case / "grade"))
    return case


def _checked_paths(paths):
    result = {}
    for raw in paths:
        path = absolute(raw)
        try:
            mode = path.stat().st_mode
        except OSError as exc:
            raise NativeAccessUnavailable(f"The coordinator cannot inspect protected path {path}") from exc
        if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
            raise NativeAccessViolation(f"Private path must be a regular file or directory: {path}")
        result[str(path)] = stat.S_ISDIR(mode)
    if not result:
        raise NativeAccessUnavailable("No private host paths were configured")
    return result


def _current_user_identity():
    """Measure all three IDs even when Python lacks getresuid/getresgid."""
    if hasattr(os, "getresuid") and hasattr(os, "getresgid"):
        uids, gids = os.getresuid(), os.getresgid()
    elif sys.platform == "darwin":
        # Darwin ps exposes the saved IDs as separate fields. Never infer them
        # from the effective IDs or use this for the isolated service profile.
        try:
            row = subprocess.check_output(
                ["/bin/ps", "-p", str(os.getpid()), "-o", "ruid=", "-o", "uid=", "-o", "svuid=",
                 "-o", "rgid=", "-o", "gid=", "-o", "svgid="], env={"LC_ALL": "C"}, text=True, timeout=5)
            ruid, uid, suid, rgid, gid, sgid = map(int, row.split())
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise NativeAccessUnavailable("Cannot measure the current native account IDs") from exc
        if (ruid, uid, rgid, gid) != (os.getuid(), os.geteuid(), os.getgid(), os.getegid()):
            raise NativeAccessViolation("Measured native account IDs changed during inspection")
        uids, gids = (ruid, uid, suid), (rgid, gid, sgid)
    else:
        raise NativeAccessUnavailable("This host cannot measure saved user and group IDs")
    return {"uids": list(uids), "gids": list(gids), "groups": sorted(os.getgroups())}


def _inspect(root, runtime, public, private_paths, *, pid=None, url=None, trusted_paths=(), readable=()):
    policy = host_policy(runtime)
    if policy.get("mode") == "current_user":
        missing = [str(p) for p in (*trusted_paths, *readable) if not os.access(p, os.R_OK)]
        if missing:
            raise NativeAccessUnavailable(f"Missing native run inputs: {missing}")
        writable = public is not None and os.access(public, os.R_OK | os.W_OK | os.X_OK)
        if public is not None and not writable:
            raise NativeAccessUnavailable(f"Run directory is not writable: {public}")
        identity = _current_user_identity()
        statuses = {}
        catalog = None
        if url is not None:
            endpoint = urlsplit(url)
            connection = HTTPConnection(endpoint.hostname, endpoint.port, timeout=10)
            try:
                connection.request("GET", "/api/games")
                with connection.getresponse() as response:
                    statuses["/api/games"] = response.status
                    if sys.platform == "darwin" and pid is not None and response.status == 200:
                        data = response.read()
                        try:
                            ids = sorted(entry["game_id"] for entry in json.loads(data))
                        except (ValueError, TypeError, KeyError) as exc:
                            raise NativeAccessViolation("Invalid public service catalog") from exc
                        pinned = json.loads((Path(root) / "config/official-public25-sources.json").read_bytes())
                        if ids != sorted(pinned["games"]):
                            raise NativeAccessViolation("The native service catalog differs from the pinned games")
                        catalog = dict(game_ids=ids, response_sha256=sha256(data).hexdigest())
            finally:
                connection.close()
        result = {"identity": identity, "writable_public": writable, "private": {}, "http_status": statuses,
                  "access_profile": "current_user", "filesystem_separation_verified": False}
        if sys.platform == "darwin" and pid is not None:
            from .darwin_service import process_groups
            result["process_groups"] = process_groups()
            result["catalog"] = catalog
        return result
    private = _checked_paths([*policy["private_paths"], *private_paths])
    if public is not None:
        public = host_public(runtime, public)
        if not public.is_dir():
            raise NativeAccessUnavailable(f"Missing public run directory: {public}")
        if any(Path(path).is_relative_to(public) or public.is_relative_to(path) for path in private):
            raise NativeAccessViolation("Public run directory overlaps a protected path")
    root = absolute(root)
    trusted = [root, root / "scripts/run.jl", root / "scripts/run.py", root / "python/src/tddesc_env/serve.py",
               runtime_config(root).resolve(), root / "config/toolchains.toml", root / "config/official-public25-sources.json",
               root / "config/circuit-posterior.toml",
               absolute(runtime["python"]["executable"]), Path(__file__).resolve(), Path(__file__).with_name("native_child.py").resolve()]
    for raw in trusted_paths:
        path = Path(raw)
        if not path.is_absolute():
            raise NativeAccessViolation(f"Trusted build inputs must use absolute paths: {path}")
        trusted.extend((path, path.resolve()))
    trusted = list(dict.fromkeys(trusted))
    # Replacement through a writable ancestor would invalidate read denial and let
    # the solver substitute its own independent coordinator receipt.
    protected = {str(parent) for path in (*private, *trusted) for parent in (Path(path), *Path(path).parents)}
    request = {"private": private, "public": str(public) if public is not None else None,
               "trusted": list(map(str, trusted)), "protected_names": sorted(protected), "readable": list(map(str, readable)),
               "server_pid": pid, "url": url}
    result = subprocess.run(role_command(runtime, "solver", "inspect", []), input=json.dumps(request),
                            env=role_environment(runtime, "solver"), **credential_options(runtime, "solver"),
                            cwd="/", capture_output=True, text=True, timeout=35)
    if result.returncode:
        raise NativeAccessUnavailable(f"Unable to measure actual solver access: {result.stderr.strip()}")
    measured = json.loads(result.stdout)
    if any(not row["denied_read"] or not row["denied_traverse"] for row in measured["private"].values()):
        raise NativeAccessViolation("The actual solver can read or traverse a protected host path")
    unreadable = [path for path, allowed in measured["required_readable"].items() if not allowed]
    if unreadable:
        raise NativeAccessUnavailable(f"Configured solver lacks read access to the declared public inputs: {unreadable}")
    if public is not None and not measured["writable_public"]:
        raise NativeAccessUnavailable(f"Configured solver requires read/write/traverse access to {public}")
    if not all(measured["trusted_read_only"].values()) or not all(measured["protected_names"].values()):
        raise NativeAccessViolation("Solver can modify trusted source or host launcher")
    if pid is not None and not all(measured["protected_process"].values()):
        raise NativeAccessViolation("Solver has access to private service process state")
    return measured


def _linux_service_process(pid, port, policy):
    proc = Path("/proc") / str(pid)
    try:
        fields = dict(row.split(":", 1) for row in (proc / "status").read_text().splitlines())
        argv = os.fsdecode((proc / "cmdline").read_bytes()).rstrip("\0").split("\0")
        start_ticks = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[19])
        exe = (proc / "exe").resolve(strict=True)
        sockets = set()
        for fd in (proc / "fd").iterdir():
            try:
                sockets.add(os.readlink(fd))
            except FileNotFoundError:
                continue
        listeners = (proc / "net/tcp").read_text().splitlines()[1:]
    except (OSError, ValueError) as exc:
        raise NativeAccessUnavailable("The coordinator cannot verify the real service process and socket") from exc
    service = policy["service"]
    uids, gids = ([int(item) for item in fields[key].split()] for key in ("Uid", "Gid"))
    if (uids != [service["uid"]] * 4 or gids != [service["gid"]] * 4 or
            sorted(map(int, fields["Groups"].split())) != service["groups"] or
            (policy.get("mode") != "current_user" and
             (int(fields["NoNewPrivs"]) != 1 or any(int(fields[name], 16) for name in ("CapEff", "CapPrm"))))):
        raise NativeAccessViolation("Official service process credentials differ from the configured host identity")
    target = f"0100007F:{port:04X}"
    if not any(len(row) > 9 and row[1] == target and row[3] == "0A"
               and int(row[7]) == service["uid"] and f"socket:[{row[9]}]" in sockets
               for row in (line.split() for line in listeners)):
        raise NativeAccessViolation("The measured service does not own the public listening socket")
    return start_ticks, exe, argv


def _service_record(root, runtime, url, pid, *, launched=None):
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port or parsed.username
            or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise NativeAccessViolation("The verified official host service needs its exact loopback origin")
    if type(pid) is not int or pid <= 1:
        raise NativeAccessUnavailable("The official service PID is required for native attestation")
    policy = host_policy(runtime)
    service = policy["service"]
    extra = {}
    if sys.platform == "darwin":
        if policy.get("mode") != "current_user":
            raise NativeAccessUnavailable("Darwin service measurement requires the current-user profile")
        from .darwin_service import measure_child
        start_ticks, exe, argv, extra["darwin"] = measure_child(pid, parsed.port, service)
        if (argv[0] != runtime["python"]["executable"]
                or launched is not None and argv != [os.fspath(arg) for arg in launched]):
            raise NativeAccessViolation("Darwin service arguments differ from the coordinator's launch")
        extra["darwin"]["argv_sha256"] = sha256(b"\0".join(map(os.fsencode, argv))).hexdigest()
    else:
        start_ticks, exe, argv = _linux_service_process(pid, parsed.port, policy)
    script = absolute(root) / "python/src/tddesc_env/serve.py"
    if (len(argv) != 12 or argv[1:4] != ["-I", "-B", "-X"] or argv[5] != str(script)
            or argv[6::2] != ["--config", "--games", "--work"]
            or argv[4] != "pycache_prefix=" + str(absolute(argv[11]) / "pycache")
            or exe != absolute(runtime["python"]["executable"])):
        raise NativeAccessViolation("Unexpected official service executable or source")
    return {"pid": pid, "start_ticks": start_ticks, "uid": service["uid"], "gid": service["gid"],
            "executable": str(exe), "source": str(script), "source_sha256": sha256(script.read_bytes()).hexdigest(),
            "games": str(absolute(argv[9])), "work": str(absolute(argv[11])), "url": url.rstrip("/"), **extra}


@contextmanager
def public_parent(public, path):
    # Hold each directory by fd. A solver-owned symlink or concurrent rename
    # must never turn the coordinator into a reader/writer of private files.
    parts = Path(path).relative_to(public).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise NativeAccessViolation("Invalid public artifact path")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(public, flags)
    try:
        for component in parts[:-1]:
            child = os.open(component, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, parts[-1]
    finally:
        os.close(fd)


@contextmanager
def public_stream(public, path, mode):
    flags = {"rb": os.O_RDONLY, "ab": os.O_WRONLY | os.O_CREAT | os.O_APPEND,
             "xb": os.O_WRONLY | os.O_CREAT | os.O_EXCL}
    with public_parent(public, path) as (parent, name):
        fd = os.open(name, flags[mode] | os.O_NOFOLLOW | os.O_NONBLOCK, 0o644, dir_fd=parent)
    with os.fdopen(fd, mode) as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise NativeAccessViolation("Public artifact is not a regular file")
        yield stream


def public_bytes(public, path):
    with public_stream(public, path, "rb") as stream:
        return stream.read()


def write_public_bytes(public, path, blob):
    with public_parent(public, path) as (parent, name):
        temporary = "." + uuid4().hex + ".tmp"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(blob)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, name, src_dir_fd=parent, dst_dir_fd=parent)
            os.fsync(parent)
        finally:
            try:
                os.unlink(temporary, dir_fd=parent)
            except FileNotFoundError:
                pass


def persist_private(path, record):
    blob = json.dumps(record, ensure_ascii=False, sort_keys=True).encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def native_access_evidence(root, runtime, url, public, *, private_paths=(), service_pid=None, check_http=True):
    public = host_public(runtime, public)
    if service_pid is None:
        raise NativeAccessUnavailable("The original local service PID is required")
    service = _service_record(root, runtime, url, service_pid)
    private = public.parent / "private"
    if Path(service["work"]).parent != private or Path(service["games"]).name != "environment_files":
        raise NativeAccessViolation("The official service is not using this run's private original game data")
    verify_original_bundle(root, Path(service["games"]))
    required = [*private_paths, Path(service["games"]).parent, private, public.parent / "grade"]
    measured = _inspect(root, runtime, public, required, pid=service_pid, url=url.rstrip("/") if check_http else None)
    record = {"schema_version": 1, "execution_mode": "native_host", "public": str(public),
              "policy": host_policy(runtime), "service": service, "solver": measured}
    if record["policy"].get("mode") == "current_user":
        record.update(schema_version=2, access_profile="current_user", filesystem_separation_verified=False)
    if check_http:
        if "darwin" in service and _service_record(root, runtime, url, service_pid) != service:
            raise NativeAccessViolation("Darwin service changed during public catalog verification")
        _validate_record(record)
        persist_private(private / "native-access.json", record)
    return record


def _validate_record(record):
    try:
        policy, service, measured = record["policy"], record["service"], record["solver"]
        if record.get("access_profile") == "current_user":
            owner = policy["solver"]
            expected = {"uids": [owner["uid"]] * 3, "gids": [owner["gid"]] * 3, "groups": owner["groups"]}
            valid = (
                record["schema_version"] == 2 and record["execution_mode"] == "native_host"
                and policy.get("mode") == measured.get("access_profile") == "current_user"
                and policy["service"] == owner and service["uid"] == owner["uid"] and service["gid"] == owner["gid"]
                and measured["identity"] == expected and measured["writable_public"]
                and measured["http_status"] == {"/api/games": 200}
                and service["pid"] > 1 and service["start_ticks"] > 0
                and record.get("filesystem_separation_verified") is False
                and measured.get("filesystem_separation_verified") is False
            )
            if "darwin" in service or "process_groups" in measured:
                native = service["darwin"]
                valid = (valid and native["uids"] == expected["uids"] and native["gids"] == expected["gids"]
                         and native["groups"] == measured["process_groups"] and owner["gid"] in native["groups"]
                         and native["start_unit"] == "microseconds" and type(native["socket_generation"]) is int
                         and native["socket_generation"] > 0 and len(native["argv_sha256"]) == 64
                         and measured["catalog"]["game_ids"] and len(measured["catalog"]["response_sha256"]) == 64
                         and service["url"] == f"http://127.0.0.1:{native['port']}")
            if not valid:
                raise NativeAccessViolation("Invalid native current-user service or launcher identity")
            return
        account = policy["solver"]
        identity = measured["identity"]
        paths = measured["private"]
        private = Path(record["public"]).parent / "private"
        required = {str(private), str(private.parent / "grade"), str(Path(service["games"]).parent), *policy["private_paths"]}
        safe = (record["schema_version"] == 1 and record["execution_mode"] == "native_host"
                and service["pid"] > 1 and service["start_ticks"] > 0 and policy["service"]["uid"] == service["uid"] > 0
                and policy["service"]["gid"] == service["gid"] > 0 and account["uid"] != service["uid"]
                and account["uid"] > 0 and account["gid"] > 0 and required <= paths.keys()
                and identity == {"uids": [account["uid"]] * 4, "gids": [account["gid"]] * 4, "groups": account["groups"],
                                  "effective_caps": 0, "permitted_caps": 0, "no_new_privs": 1}
                and measured["writable_public"] and all(row == {"denied_read": True, "denied_traverse": True} for row in paths.values())
                and measured["trusted_read_only"] and all(measured["trusted_read_only"].values())
                and measured["protected_names"] and all(measured["protected_names"].values())
                and measured["protected_process"] == dict.fromkeys(("environ", "mem", "fd", "root", "cwd"), True)
                and measured["http_status"] == {"/api/games": 200, "/oracle": 404, "/debug": 404, "/state": 404, "/collision": 404})
    except (KeyError, TypeError, ValueError) as exc:
        raise NativeAccessViolation("Incomplete native public access evidence") from exc
    if not safe:
        raise NativeAccessViolation("Native public access evidence failed its measured contract")


def validate_public_access(record, *, root=None, runtime=None, public=None):
    _validate_record(record)
    if runtime is not None and host_policy(runtime) != record["policy"]:
        raise NativeAccessViolation("The configured host credentials or protected paths changed")
    if root is not None:
        source = absolute(root) / "python/src/tddesc_env/serve.py"
        if str(source) != record["service"]["source"] or sha256(source.read_bytes()).hexdigest() != record["service"]["source_sha256"]:
            raise NativeAccessViolation("The measured service source changed")
    actual = absolute(public if public is not None else record["public"])
    if str(actual) != record["public"]:
        raise NativeAccessViolation("Native evidence belongs to a different public run")
    private = actual.parent / "private" / "native-access.json"
    if private.is_symlink() or not private.is_file():
        raise NativeAccessUnavailable("No independent private access receipt exists for this run")
    if private.stat().st_mode & 0o077 or json.loads(private.read_bytes()) != record:
        raise NativeAccessViolation("The private coordinator receipt differs from public access evidence")
    return True


def check_build_access(root, runtime, paths):
    """Measure whether the configured solver can change or replace a trusted build input."""
    return _inspect(root, runtime, None, (), trusted_paths=tuple(paths))


def remote_access_evidence(root, runtime, url, public):
    if url.rstrip("/") != "https://three.arcprize.org":
        raise NativeAccessViolation("Remote production execution requires the configured official HTTPS origin")
    public = host_public(runtime, public)
    private = public.parent / "private"
    measured = _inspect(root, runtime, public, (private, public.parent / "grade"))
    record = {"schema_version": 1, "execution_mode": "native_host", "formal_source_verified": False,
              "remote_origin": url.rstrip("/"), "public": str(public), "policy": host_policy(runtime), "solver": measured}
    persist_private(private / "native-access.json", record)
    return record


def check_launch_access(root, runtime, public, *, url=None, trusted_paths=(), readable=()):
    public = host_public(runtime, public)
    path = public / "native-access.json"
    if not path.is_file():
        raise NativeAccessUnavailable("A measured native access receipt is required to launch the solver")
    record = json.loads(public_bytes(public, path))
    if record.get("remote_origin"):
        private = public.parent / "private" / "native-access.json"
        if (record["remote_origin"] != "https://three.arcprize.org" or
                (url is not None and url.rstrip("/") != record["remote_origin"])
                or record.get("formal_source_verified") is not False or record.get("policy") != host_policy(runtime)
                or record.get("public") != str(public) or private.is_symlink() or not private.is_file()
                or private.stat().st_mode & 0o077 or json.loads(private.read_bytes()) != record):
            raise NativeAccessViolation("The original remote execution access receipt is unavailable or has changed")
    else:
        validate_public_access(record, root=root, runtime=runtime, public=public)
        if url is not None and _service_record(root, runtime, url, record["service"]["pid"]) != record["service"]:
            raise NativeAccessViolation("The live original local service differs from the recorded process")
    _inspect(root, runtime, public, record["solver"]["private"], trusted_paths=trusted_paths, readable=readable)
    return record


def run_native_solver(root, runtime, command, public, *, capture_output=False, text=False, timeout=None, check=False,
                      stdout=None, stderr=None, live_url=None):
    public = host_public(runtime, public)
    check_launch_access(root, runtime, public, url=live_url)
    if capture_output:
        if stdout is not None or stderr is not None:
            raise ValueError("capture_output conflicts with stdout or stderr")
        stdout, stderr = subprocess.PIPE, subprocess.PIPE
    with native_process(runtime, "solver", command, cwd=public, text=text, stdout=stdout, stderr=stderr) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        finally:
            stop_native_process(proc)
    result = subprocess.CompletedProcess(command, proc.returncode, out, err)
    if check:
        result.check_returncode()
    return result


def verify_original_bundle(root, games):
    catalog = games.parent / "offline_public_games_manifest.json"
    pin_path = Path(root) / "config/official-public25-sources.json"
    if games.name != "environment_files" or not catalog.is_file() or not pin_path.is_file():
        raise NativeAccessUnavailable("Original public game catalog, source pins and installed game files are required")
    pin = json.loads(pin_path.read_bytes())
    if sha256(catalog.read_bytes()).hexdigest() != pin["catalog_sha256"]:
        raise NativeAccessViolation("Official offline catalog differs from the pinned original")
    expected = set()
    for game, hashes in pin["games"].items():
        base, revision = game.split("-")
        folder = games / base / revision
        for filename, key in ((base + ".py", "source_sha256"), ("metadata.json", "metadata_sha256")):
            path = folder / filename
            expected.add(path)
            if not path.is_file() or path.is_symlink() or sha256(path.read_bytes()).hexdigest() != hashes[key]:
                raise NativeAccessViolation(f"Original game file differs from its pinned source: {game}/{filename}")
    for path in games.rglob("*"):
        if path.is_symlink():
            raise NativeAccessViolation("The official game tree contains an unpinned symbolic link")
        if path.is_dir() or path in expected:
            continue
        if (path.parent.name == "__pycache__" and path.suffix == ".pyc" and
                path.parent.parent / (path.name.split(".", 1)[0] + ".py") in expected):
            continue
        raise NativeAccessViolation(f"Unexpected file in the official game tree: {path}")


@contextmanager
def environment_server(root, runtime, server_config, games, work, log, *, startup_timeout=20):
    games, work, log = absolute(games), absolute(work), absolute(log)
    verify_original_bundle(root, games)
    public = host_public(runtime, work.parent.parent / "public")
    if work.parent.name != "private" or log.parent != public.parent / "grade" or work.exists() or log.exists():
        raise NativeAccessViolation("The official server needs a fresh private work path and protected grade log")
    # Existing directory access is an operator configuration. Never change ownership or permissions.
    _inspect(root, runtime, public, (games.parent, work.parent, log.parent))
    command = [runtime["python"]["executable"], "-I", "-B", "-X", f"pycache_prefix={work / 'pycache'}",
               absolute(root) / "python/src/tddesc_env/serve.py",
               "--config", absolute(server_config), "--games", games, "--work", work]
    with log.open("xb") as output, native_process(runtime, "service", command, cwd="/", stdout=output, stderr=output) as server:
        try:
            deadline = monotonic() + startup_timeout
            ready = work / "ready.json"
            while not ready.is_file():
                exit_code = server.poll()
                if exit_code is not None or monotonic() >= deadline:
                    raise EnvironmentStartupError(log, exit_code)
                sleep(0.05)
            port = json.loads(ready.read_bytes())["port"]
            url = f"http://127.0.0.1:{int(port)}"
            _service_record(root, runtime, url, server.pid, launched=command)
            yield url, server.pid
        finally:
            stop_native_process(server)

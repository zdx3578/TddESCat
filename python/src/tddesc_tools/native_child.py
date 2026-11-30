"""Launch a native process or measure its access after the host changed identity."""

import ctypes
import errno
import json
import os
import resource
import stat
import sys
import urllib.error
import urllib.request


def identity():
    status = dict(line.rstrip().split(":", 1) for line in open("/proc/self/status", encoding="ascii"))
    return {
        "uids": list(map(int, status["Uid"].split())),
        "gids": list(map(int, status["Gid"].split())),
        "groups": sorted(os.getgroups()),
        "effective_caps": int(status["CapEff"], 16),
        "permitted_caps": int(status["CapPrm"], 16),
        "no_new_privs": int(status["NoNewPrivs"]),
    }


def can_replace(path):
    parent = os.path.dirname(path)
    if path == parent or not os.access(parent, os.W_OK | os.X_OK):
        return False
    try:
        directory, entry = os.stat(parent), os.lstat(path)
    except PermissionError:
        return False
    if directory.st_mode & stat.S_ISVTX:
        return os.geteuid() in (directory.st_uid, entry.st_uid)
    return True


def inspect_access(request):
    restricted = {}
    for path, directory in request["private"].items():
        try:
            if directory:
                with os.scandir(path) as entries:
                    next(entries, None)
            else:
                with open(path, "rb") as stream:
                    stream.read(1)
        except OSError as exc:
            denied = exc.errno in (errno.EACCES, errno.EPERM)
        else:
            denied = False
        restricted[path] = {"denied_read": denied, "denied_traverse": not directory or not os.access(path, os.X_OK)}
    public = request.get("public")
    record = {
        "private": restricted,
        "writable_public": bool(public and os.access(public, os.R_OK | os.W_OK | os.X_OK)),
        "trusted_read_only": {path: not os.access(path, os.W_OK) for path in request["trusted"]},
        "required_readable": {path: os.access(path, os.R_OK | (os.X_OK if os.path.isdir(path) else 0))
                              for path in request.get("readable", [])},
        "protected_names": {path: not can_replace(path) for path in request["protected_names"]},
    }
    if request.get("server_pid"):
        pid = request["server_pid"]
        record["protected_process"] = {
            name: all(not os.access(f"/proc/{pid}/{name}", mode) for mode in modes)
            for name, modes in (("environ", (os.R_OK,)), ("mem", (os.R_OK,)), ("fd", (os.R_OK, os.X_OK)),
                                ("root", (os.X_OK,)), ("cwd", (os.X_OK,)))
        }
    if url := request.get("url"):
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args):
                return None

        client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        statuses = {}
        for path in ("/api/games", "/oracle", "/debug", "/state", "/collision"):
            try:
                with client.open(url + path, timeout=5) as response:
                    statuses[path] = response.status
            except urllib.error.HTTPError as exc:
                statuses[path] = exc.code
        record["http_status"] = statuses
    return record


def main():
    uid, gid, groups, mask, operation, *args = sys.argv[1:]
    # PR_SET_NO_NEW_PRIVS is inherited across exec and disallows gaining privilege.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_NO_NEW_PRIVS)")
    actual = identity()
    if (int(uid) == 0 or actual["uids"] != [int(uid)] * 4 or actual["gids"] != [int(gid)] * 4
            or actual["groups"] != json.loads(groups) or actual["effective_caps"] or actual["permitted_caps"]
            or actual["no_new_privs"] != 1):
        raise PermissionError("Native child credentials differ from the configured least-privilege account")
    os.umask(int(mask, 8))
    if operation == "inspect":
        print(json.dumps({"identity": actual, **inspect_access(json.load(sys.stdin))}))
        return
    if operation != "exec" or not args:
        raise ValueError("Unknown native host operation")
    if args[0] != "none":
        limit = int(args[0])
        if limit <= 0:
            raise ValueError("Invalid per-process address-space limit")
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard != resource.RLIM_INFINITY and hard < limit:
            raise ValueError("Inherited address-space limit is lower than the requested limit")
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    os.execvpe(args[1], args[1:], os.environ)


if __name__ == "__main__":
    main()

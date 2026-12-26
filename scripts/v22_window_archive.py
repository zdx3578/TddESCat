"""Stream, fingerprint and replay the full public window report without expanding it in RAM."""
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

FORMAT = "json-gzip-v1"
PLAIN = "windows.json"
ARCHIVE = PLAIN+".gz"
METADATA = "windows.seal.json"
CHUNK = 1 << 20


def require(condition, message):
    if not condition:
        raise ValueError("window report: "+message)


def report_name(seal):
    if not seal or "window_storage" not in seal:
        return PLAIN
    require(seal["window_storage"] == FORMAT, "unknown encoding")
    return ARCHIVE


def opened(path):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("window report: not a regular file")
    return os.fdopen(fd, "rb")


def record(path):
    with opened(path) as stream:
        return json.load(stream)


def fingerprint(stream, sink=None):
    digest = sha256()
    count = 0
    while chunk := stream.read(CHUNK):
        digest.update(chunk)
        count += len(chunk)
        if sink is not None:
            sink.write(chunk)
    require(count > 0, "empty report")
    return count, digest.hexdigest()


def publish(path, chunks, writer):
    """Use the ordinary atomic diagnostic writer. Observe the exact input byte stream once."""
    require(path.name == ARCHIVE, "wrong archive name")
    identity = dict(format=FORMAT, file=ARCHIVE)

    def measured():
        digest = sha256()
        count = 0
        for chunk in chunks:
            digest.update(chunk)
            count += len(chunk)
            yield chunk
        require(count > 0, "empty JSON stream")
        identity.update(json_bytes=count, json_sha256=digest.hexdigest())

    writer(path, measured())
    with opened(path) as stream:
        identity["bytes"], identity["sha256"] = fingerprint(stream)
    writer(path.with_name(METADATA), [(json.dumps(identity, sort_keys=True)+"\n").encode("ascii")])
    return identity


def verify(folder, seal, row=None, *, sink=None):
    """Bind the original command, archived bytes, gzip trailer and decoded bytes."""
    name = report_name(seal)
    command = record(folder/"windows.command.json")
    argv = command["argv"]
    extra = ["--seal-windows"] if name == ARCHIVE else []
    require(type(command["returncode"]) is int and command["returncode"] == 0
            and len(argv) == 10+len(extra) and argv[1:7] == ["-B", "-u", "-m", "scripts.v14_public_validation",
                                                            "windows", "--public"]
            and argv[8:-1] == [*extra, "--output"] and Path(argv[-1]).name == name, "changed output command")
    if row and "capture" in row:
        capture = Path(row["capture"])
        attempt = row["original"]["selected"]
        public = capture/row["game"]/("transport-retry" if attempt == "transport-retry" else "")/"public"
        require(attempt in ("initial", "transport-retry") and argv[7] == str(public)
                and Path(argv[-1]).parent.name == row["game"], "different selected attempt")
    other = folder/(ARCHIVE if name == PLAIN else PLAIN)
    require(not other.exists() and not other.is_symlink(), "ambiguous report files")
    if name == PLAIN:
        require("window_archive" not in (row or {}) and not (folder/METADATA).exists(), "changed storage contract")
        # Legacy collections only published plain JSON and no content digest.
        with opened(folder/name) as stream:
            if sink is not None:
                fingerprint(stream, sink)
            else:
                require(os.fstat(stream.fileno()).st_size > 0, "empty legacy report")
        return None
    identity = record(folder/METADATA)
    require(set(identity) == {"format", "file", "bytes", "sha256", "json_bytes", "json_sha256"}
            and identity["file"] == name and identity["format"] == FORMAT
            and type(identity["bytes"]) is type(identity["json_bytes"]) is int
            and (row is None or row.get("window_archive") == identity), "changed archive seal")
    with opened(folder/name) as stream:
        require(fingerprint(stream) == (identity["bytes"], identity["sha256"]), "changed archive bytes")
        stream.seek(0)
        with gzip.GzipFile(fileobj=stream, mode="rb") as decoded:
            require(fingerprint(decoded, sink) == (identity["json_bytes"], identity["json_sha256"]),
                    "changed JSON bytes")
    return identity


def summary(rows):
    items = {row["game"]: row["window_archive"] for row in rows}
    require(items and len(items) == len(rows), "missing or duplicated window reports")
    payload = json.dumps(items, sort_keys=True, separators=(",", ":")).encode()
    return dict(format=FORMAT, files=len(items), sha256=sha256(payload).hexdigest(),
                bytes=sum(row["bytes"] for row in items.values()), json_bytes=sum(row["json_bytes"] for row in items.values()))


def restore(folder, seal, row, output):
    """Publish only a complete verified replay. Existing files are never replaced."""
    require(output.parent.resolve() != folder.resolve() or output.name not in (PLAIN, ARCHIVE, METADATA),
            "keep the original evidence unambiguous")
    with NamedTemporaryFile(mode="wb", dir=output.parent, prefix=".windows-") as stream:
        identity = verify(folder, seal, row, sink=stream)
        stream.flush()
        os.link(stream.name, output)
    return identity


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="One game under checks/")
    parser.add_argument("--output", type=Path, help="Restore the original JSON bytes to a fresh file")
    args = parser.parse_args()
    folder = args.directory.resolve(strict=True)
    row = record(folder/"status.json")
    require(folder.name == row["game"] and row["status"] == "audited", "unverified capture")
    profile = folder.parents[1]/"profiles"/folder.name/"launch.json"
    seal = record(profile if profile.exists() else folder.parent/"manifest.json")
    result = (restore(folder, seal, row, args.output) if args.output else verify(folder, seal, row))
    print(json.dumps(result or {"file": PLAIN, "legacy": True, "sealed": False}, sort_keys=True))


if __name__ == "__main__":
    main()

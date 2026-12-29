"""Lossless, read-only Public25 evidence transport. No solver writes or acceptance decisions."""
import argparse
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import sys
import zlib

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]

from scripts import v14_public_prefix as prefix
from scripts import v22_archive_codecs as codecs
from scripts.v22_window_archive import CHUNK, opened, write_gzip

FORMAT = "public-files/gzip-v1"
ZSTD_FORMAT = "public-files/zstd-v1"
ZSTD_BLOCK = 1 << 20
DATA = "records.gz"
PAYLOAD = {FORMAT: DATA, ZSTD_FORMAT: "records.zst"}
INDEX = "records.seal.json"
FULL = "finished_public"
PAID = "paid_action_files"


def require(condition, detail):
    if not condition:
        raise ValueError("public archive: " + detail)


def digest(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def safe_name(name):
    require(isinstance(name, str) and name and "\x00" not in name and "\\" not in name
            and all(s not in ("", ".", "..") for s in name.split("/")), "invalid relative name")
    return name


def directory(path):
    path = Path(path).absolute()
    require(path.is_dir() and path.resolve(strict=True) == path, "expected an unlinked directory")
    return path


def fresh(path, *excluded):
    path = Path(path).absolute()
    directory(path.parent)
    require(path.name not in ("", ".", "..") and not any(path.is_relative_to(p) for p in excluded),
            "output would change original files")
    path.mkdir(mode=0o700)
    return path


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def attributes(info):
    return dict(mode=info.st_mode & 0o777, mtime_ns=info.st_mtime_ns)


def inventory(public):
    """Record empty directories too. Do not follow links or silently skip inaccessible children."""
    dirs, files = {}, {}

    def walk(root):
        for item in root.iterdir():
            name = safe_name(item.relative_to(public).as_posix())
            info = item.lstat()
            if stat.S_ISDIR(info.st_mode):
                dirs[name] = attributes(info)
                walk(item)
            else:
                require(stat.S_ISREG(info.st_mode), "non-regular evidence: " + name)
                files[name] = stamp(info)
    walk(public)
    return dirs, files


def paid_files(public, count):
    """Select only paid command inputs, outcomes, receipts and dispatch references.

    Later work, mutable heads, future observations and the solver's full checkpoint
    graph are excluded. This scope cannot serve as a complete solver restart.
    """
    from scripts.check_v13_process import check_dispatch_seal, check_receipt_command

    require(type(count) is int and count > 0, "invalid paid action count")
    selected = prefix.choose_prefix(public, count)
    require(selected and selected[0]["action"]["id"] == 0
            and sum(bool(e["action"]["id"]) for e in selected) == count, "incomplete public prefix")
    game = selected[0]["version_refs"]["game"]
    expected = {}
    roots = set()

    def pin(name, key):
        require(digest(key) and expected.setdefault(safe_name(name), key) == key, "conflicting evidence")
        return key

    def record(name):
        raw, _ = prefix.read_public_file(public, name)
        pin(name, sha256(raw).hexdigest())
        return json.loads(raw)

    def journal(event, phase):
        ref = record("learning/cognitive-journal/" + event["event_id"] + "-" + phase + ".json")["manifest"]
        item = json.loads(prefix.public_blob(public, ref))
        require(item["event"] == event["event_id"] and item["response"] == event["response_blob"]
                and type(item["sequence"]) is int and item["sequence"] == event["sequence"]
                and item["changes"]["phase"] == phase, "journal belongs to another command")
        pin("blobs/" + ref, ref)
        roots.add(ref)

    session = record("learning/session.json")
    require(type(session.get("paid_check_version")) is int and session["paid_check_version"] == 1,
            "no paid command protocol")
    previous = None
    for event in selected:
        prefix.check_event_names(event)
        ref, name = event["event_id"], event["command_ref"] + ".json"
        require(encode(event) == encode(record("events/" + ref + ".json")) and event["version_refs"]["game"] == game
                and type(event["action"]["id"]) is int and event["action"]["id"] >= 0
                and event["before_ref"] == (previous[0]["event_id"] if previous else None)
                and type(event["sequence"]) is int and event["sequence"] == int(event["command_ref"][1:])
                and (not previous or event["sequence"] == previous[0]["sequence"] + 1),
                "changed command prefix")
        command = record("commands/" + name)
        check_receipt_command(command, event, game)
        response = prefix.confirmed_public_response(public, event, command)
        pin("blobs/" + event["response_blob"], event["response_blob"])
        journal(event, "settled")
        if event["action"]["id"]:
            decision = check_dispatch_seal(public, event, command, previous)
            require(decision is not None and previous, "missing dispatch")
            journal(previous[0], "dispatch")
            seal = event["dispatch"]
            pin("decisions/" + name, seal["decision_sha256"])
            pin("predictions/" + name, seal["prediction_sha256"])
            payment = record("learning/paid-checks/" + name)
            check = pin("checks/" + name, payment["check"])
            prefix.checked_payment_seal(public, session, decision, event, seal["decision_sha256"], check)
            for key in prefix.effect_question_list_entries(decision):
                pin("blobs/" + key, key)
            for chunk in (prefix.effect_declarations_storage(decision) or {}).get("chunks", ()):
                pin("blobs/" + chunk["sha256"], chunk["sha256"])
        else:
            record("predictions/" + name)
        previous = event, response
    # A journal may have been published before an interrupted head swap.
    cursor = json.loads(prefix.read_public_file(public, "learning/cognitive-current.json")[0])["manifest"]
    seen = set()
    while cursor and roots:
        require(cursor not in seen, "cyclic checkpoint ancestry")
        seen.add(cursor)
        roots.discard(cursor)
        cursor = json.loads(prefix.public_blob(public, cursor))["parent"]
    require(not roots, "uncommitted command prefix")
    return expected, dict(scope=PAID, game=game, paid=count, cutoff=selected[-1]["event_id"],
                          prefix_sha256=prefix.prefix_identity(selected))


def select(public, count):
    raw, _ = prefix.read_public_file(public, "supervision.json")
    supervision = json.loads(raw)
    if count is None:
        require(supervision["state"] == "FINISHED", "full archive requires a finished game")
        dirs, files = inventory(public)
        expected = {"supervision.json": sha256(raw).hexdigest()}
        source = dict(scope=FULL, root=attributes(public.stat()))
    else:
        require(supervision["state"] in ("RUNNING", "FINISHED"), "unexpected supervision state")
        expected, source = paid_files(public, count)
        dirs, files = {}, {}
        for name in expected:
            with prefix.open_public_file(public, name) as (_, info):
                files[name] = stamp(info)
    source["implementation_commit"] = supervision["implementation_commit"]
    return source, dirs, files, expected


class _Member:
    def __init__(self, output):
        self.output = output
        self.sha = sha256()

    def write(self, part):
        self.sha.update(part)
        self.output.write(part)


def append(stream, public, name, original, expected, encoder):
    with prefix.open_public_file(public, name) as (raw, info):
        require(stamp(info) == original, "changed source: " + name)
        start, member, h = stream.tell(), _Member(stream), sha256()

        def chunks():
            while part := raw.read(CHUNK):
                h.update(part)
                yield part

        extra = {}
        if isinstance(encoder, codecs.Zstd):
            frames = []
            while raw.tell() < info.st_size or not frames:
                size = min(ZSTD_BLOCK, info.st_size - raw.tell())
                data = raw.read(size)
                require(len(data) == size, "short original: " + name)
                h.update(data)
                frame = encoder.encode(data)
                frames.append(len(frame))
                member.write(frame)
            extra["frames"] = frames
        elif encoder is not None and info.st_size <= codecs.GZIP_LIMIT:
            data = raw.read(info.st_size)
            h.update(data)
            member.write(encoder(data))
        else:
            write_gzip(member, chunks())
        require(raw.tell() == info.st_size and stamp(os.fstat(raw.fileno())) == original,
                "source changed during read: " + name)
        if name.startswith("blobs/"):
            expected = name.removeprefix("blobs/")
        require(expected is None or h.hexdigest() == expected, "unbound contents: " + name)
        return dict(path=name, offset=start, packed=stream.tell() - start, packed_sha256=member.sha.hexdigest(),
                    size=info.st_size, sha256=h.hexdigest(), **attributes(info), **extra)


def pack(public, destination, *, paid=None, codec="gzip"):
    """Write only a new archive. Publish the external index last, after another source inventory."""
    require(codec in ("gzip", "libdeflate", "zstd"), "unknown codec")
    fmt = ZSTD_FORMAT if codec == "zstd" else FORMAT
    writer = codecs.deflater() if codec == "libdeflate" else nullcontext(codecs.Zstd() if codec == "zstd" else None)
    public = directory(public)
    selection = select(public, paid)
    source, dirs, files, expected = selection
    items = []
    dest = fresh(destination, public)
    with writer as encoder, (dest/PAYLOAD[fmt]).open("xb") as stream:
        for name in sorted(files):
            items.append(append(stream, public, name, files[name], expected.get(name), encoder))
        length = stream.tell()
        stream.flush()
        os.fsync(stream.fileno())
    # A same-size rewrite can share the original filesystem timestamp.
    # Reopen and hash every source before publishing a detached index.
    for entry in items:
        name = entry["path"]
        key, info = prefix.read_public_file(public, name, digest=True)
        require(stamp(info) == files[name] and key == entry["sha256"], "source changed: " + name)
    require(select(public, paid) == selection, "source changed before sealing")
    data = encode(dict(format=fmt, public=str(public), source=source, directories=dirs, entries=items, bytes=length))
    with (dest/INDEX).open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return PublicArchive(dest, sha256(data).hexdigest()).verify()


def checked_attributes(row):
    require(type(row["mode"]) is int and 0 <= row["mode"] <= 0o777 and type(row["mtime_ns"]) is int,
            "invalid file attributes")


def validate(index, zstd=None):
    source = index["source"]
    require(set(index) == {"format", "public", "source", "directories", "entries", "bytes"}
            and index["format"] in PAYLOAD and source["scope"] in (PAID, FULL)
            and Path(index["public"]).is_absolute() and type(index["bytes"]) is int
            and type(index["directories"]) is dict and type(index["entries"]) is list and index["entries"],
            "invalid index")
    dirs = index["directories"]
    if source["scope"] == FULL:
        require(set(source) == {"scope", "root", "implementation_commit"}, "invalid full archive identity")
        checked_attributes(source["root"])
    else:
        require(set(source) == {"scope", "paid", "implementation_commit", "game", "cutoff", "prefix_sha256"}
                and not dirs and type(source["paid"]) is int and source["paid"] > 0
                and digest(source["prefix_sha256"]), "invalid prefix identity")
    for name, row in dirs.items():
        safe_name(name)
        require("/" not in name or name.rsplit("/", 1)[0] in dirs, "missing directory")
        checked_attributes(row)
    fields = {"path", "offset", "size", "packed", "sha256", "packed_sha256", "mode", "mtime_ns"}
    if zstd is not None:
        fields.add("frames")
    at, previous, paths = 0, "", {}
    for row in index["entries"]:
        require(type(row) is dict and row.keys() == fields, "invalid member fields")
        name = safe_name(row["path"])
        checked_attributes(row)
        require(name > previous and name not in dirs and type(row["offset"]) is int and row["offset"] == at
                and type(row["size"]) is int and row["size"] >= 0 and type(row["packed"]) is int and row["packed"] > 0
                and digest(row["sha256"]) and digest(row["packed_sha256"]), "changed file inventory")
        require("/" not in name or (name.rsplit("/", 1)[0] in dirs if source["scope"] == FULL
                else not any(p.as_posix() in paths for p in Path(name).parents)), "conflicting paths")
        if name.startswith("blobs/"):
            require(row["sha256"] == name.removeprefix("blobs/"), "changed content identifier")
        if zstd is not None:
            frames = row["frames"]
            require(type(frames) is list and len(frames) == max(1, (row["size"] + ZSTD_BLOCK - 1) // ZSTD_BLOCK)
                    and all(type(n) is int and 0 < n <= zstd.bound(min(ZSTD_BLOCK, row["size"] - i * ZSTD_BLOCK))
                            for i, n in enumerate(frames)) and sum(frames) == row["packed"],
                    "invalid Zstd frame boundaries")
        previous, paths[name] = name, row
        at += row["packed"]
    require(at == index["bytes"], "wrong payload length")
    return paths


def gzip_blocks(stream, entry, packed):
    left, size = entry["packed"], 0
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    while left:
        part = stream.read(min(left, CHUNK))
        require(part and not decoder.eof, "short or concatenated member")
        left -= len(part)
        packed.update(part)
        while part:
            try:
                block = decoder.decompress(part, min(CHUNK, entry["size"] - size + 1))
            except zlib.error as exc:
                raise ValueError("public archive: damaged gzip member") from exc
            require(not decoder.unused_data, "trailing member data")
            part = decoder.unconsumed_tail
            size += len(block)
            require(size <= entry["size"], "excess member output")
            yield block
    require(decoder.eof, "incomplete gzip member")


def zstd_blocks(stream, entry, packed, zstd):
    for i, length in enumerate(entry["frames"]):
        part = stream.read(length)
        require(len(part) == length, "short Zstd frame")
        packed.update(part)
        yield zstd.decode(part, min(ZSTD_BLOCK, entry["size"] - i * ZSTD_BLOCK))


def decode(stream, entry, sink, zstd=None):
    """Consume exactly one indexed member, checking compressed and original byte streams."""
    stream.seek(entry["offset"])
    raw, packed = sha256(), sha256()
    size = 0
    blocks = zstd_blocks(stream, entry, packed, zstd) if zstd is not None else gzip_blocks(stream, entry, packed)
    for block in blocks:
        size += len(block)
        raw.update(block)
        if sink is not None:
            sink.write(block)
    require(size == entry["size"] and raw.hexdigest() == entry["sha256"]
            and packed.hexdigest() == entry["packed_sha256"], "original or packed digest changed")


def set_attributes(path, row):
    os.chmod(path, row["mode"])
    os.utime(path, ns=(row["mtime_ns"], row["mtime_ns"]))


class PublicArchive:
    """Use the expected SHA-256 from the publisher. Never trust a self-declared index."""

    def __init__(self, folder, index_sha256):
        self.folder = directory(folder)
        with opened(self.folder/INDEX) as stream:
            raw = stream.read()
        require(sha256(raw).hexdigest() == index_sha256, "changed index")
        self._index = json.loads(raw)
        require(encode(self._index) == raw, "ambiguous index")
        self._zstd = codecs.Zstd() if self._index["format"] == ZSTD_FORMAT else None
        self._entries = validate(self._index, self._zstd)
        self._payload = PAYLOAD[self._index["format"]]
        self._seal = index_sha256

    def _open(self):
        require(not any(os.path.lexists(self.folder/name) for name in PAYLOAD.values() if name != self._payload),
                "ambiguous archive payload")
        stream = opened(self.folder/self._payload)
        if os.fstat(stream.fileno()).st_size != self._index["bytes"]:
            stream.close()
            raise ValueError("public archive: changed payload length")
        return stream

    def _check_index(self):
        with opened(self.folder/INDEX) as stream:
            require(sha256(stream.read()).hexdigest() == self._seal, "changed index")

    def read(self, name, *, digest_only=False):
        """Authenticate the requested bytes only. Use verify() for every other member."""
        entry = self._entries[safe_name(str(name))]
        out = None if digest_only else BytesIO()
        with self._open() as stream:
            decode(stream, entry, out, self._zstd)
        return entry["sha256"] if digest_only else out.getvalue()

    def verify(self, *, public=None):
        """Check all members. Optionally reopen and compare every selected source file."""
        self._check_index()
        source = self._index["source"]
        if public is not None:
            public = directory(public)
            selection = select(public, source.get("paid"))
            identity, dirs, files, _ = selection
            require(source == identity and dirs == self._index["directories"] and files.keys() == self._entries.keys(),
                    "source inventory changed")
        with self._open() as stream:
            before = stamp(os.fstat(stream.fileno()))
            for name, entry in self._entries.items():
                decode(stream, entry, None, self._zstd)
                if public is not None:
                    key, info = prefix.read_public_file(public, name, digest=True)
                    require(key == entry["sha256"] and stamp(info) == files[name]
                            and attributes(info).items() <= entry.items(), "different original: " + name)
            require(before == stamp(os.fstat(stream.fileno())), "payload changed during verification")
        if public is not None:
            require(selection == select(public, source.get("paid")), "source changed during verification")
        self._check_index()
        return dict(format=self._index["format"], source=deepcopy(source), index_sha256=self._seal, files=len(self._entries),
                    original_bytes=sum(x["size"] for x in self._entries.values()), packed_bytes=self._index["bytes"],
                    verified_against_original=public is not None, formal_acceptance=False)

    def restore(self, destination):
        """Publish a fresh tree only after every entry has passed both integrity checks."""
        self._check_index()
        dest = fresh(destination, self.folder, Path(self._index["public"]))
        work = dest/".partial"
        work.mkdir(mode=0o700)
        dirs = self._index["directories"]
        for name in sorted(dirs):
            (work/name).mkdir()
        with self._open() as stream:
            before = stamp(os.fstat(stream.fileno()))
            for name, entry in self._entries.items():
                target = work/name
                if not dirs:
                    target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as sink:
                    decode(stream, entry, sink, self._zstd)
                set_attributes(target, entry)
            require(before == stamp(os.fstat(stream.fileno())), "payload changed during restoration")
        for name in sorted(dirs, reverse=True):
            set_attributes(work/name, dirs[name])
        scope = self._index["source"]
        if scope["scope"] == FULL:
            set_attributes(work, scope["root"])
        final = dest/("public" if scope["scope"] == FULL else "paid-files")
        self._check_index()
        work.rename(final)
        return final


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("pack")
    create.add_argument("public", type=Path)
    create.add_argument("destination", type=Path)
    create.add_argument("--paid", type=int, help="only this many confirmed paid actions and their listed files")
    create.add_argument("--codec", choices=("gzip", "libdeflate", "zstd"), default="gzip",
                        help="libdeflate produces standard gzip. Zstd uses a distinct block index and libzstd.")
    for op in ("verify", "restore"):
        reader = sub.add_parser(op)
        reader.add_argument("archive", type=Path)
        reader.add_argument("--index-sha256", required=True)
        if op == "verify":
            reader.add_argument("--public", type=Path)
        else:
            reader.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "pack":
        report = pack(args.public, args.destination, paid=args.paid, codec=args.codec)
    else:
        archive = PublicArchive(args.archive, args.index_sha256)
        if args.command == "restore":
            report = dict(restored=str(archive.restore(args.destination)), formal_acceptance=False)
        else:
            report = archive.verify(public=args.public)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()

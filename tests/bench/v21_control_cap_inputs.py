"""Select public inputs for a declared offline intervention. No SDK or game implementation is imported."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import gzip
import json
import tarfile

from tests.bench.v21_unseen_protocol import (
    BATCHES, Issue, canonical, combine, development, digest, events, require,
)

ARCHIVE = "8d9c2ebc0e75dd40d4b4e92d25d04a05f29706b68534a8d29143835fca6e3094"
REGISTER = "2755ecce721dc0a1384f780ffa9bc1dcf4b82764bfa80855ce525c7567b6ea9b"
FIFTH = "opened-development"
SERIES = (*BATCHES, FIFTH)


def read(path):
    return json.loads(path.read_bytes())


def stamp(obj):
    return sha256(canonical(obj)).hexdigest()


def histories(project, evidence, game, temporary):
    """Only the wrapper sees the archive and game keys. No model receives them."""
    folder = evidence / "fresh-41"
    registration = folder / "registered.json"
    archive = folder / "frozen.tar.xz"
    require(digest(registration) == REGISTER and digest(archive) == ARCHIVE, "unexpected archive")
    source = read(registration)["source"]
    require(game in source["games"] and game == Path(game).name, "unregistered game")
    filename = game+".jsonl.gz"
    files = {}
    catalog = None
    for batch in BATCHES:
        path = development(project, batch) / filename
        require(digest(path) == source["history"][batch][filename], "changed development history")
        meta = read(path.parent / "identity.json")
        require(game in meta["games"] and meta["sdk"] == source["sdk"], "different SDK")
        if not catalog:
            catalog = meta["catalog_sha256"]
        require(catalog == meta["catalog_sha256"], "different catalog")
        files[batch] = path
    path = temporary / filename
    with tarfile.open(archive, mode="r|xz") as tar:
        for entry in tar:
            if entry.name != "live/public/"+filename:
                continue
            require(entry.isreg() and FIFTH not in files, "duplicate or linked record")
            with tar.extractfile(entry) as stream, path.open("xb") as out:
                out.write(stream.read())
            files[FIFTH] = path
    require(tuple(files) == SERIES, "missing open-development stream")
    return files, dict(game=game, archive=ARCHIVE, registered=REGISTER, sdk=source["sdk"], catalog=catalog,
                       captures={tag: digest(p) for tag, p in files.items()})


def tape(file):
    """Yield a single public prefix at a time. Cover all reset and ordinary receipts."""
    prefix = b""
    command = None
    for offset, event in enumerate(events(file)):
        if isinstance(event, Issue):
            require(command is None, "unpaired dispatch")
            command = event.command
            continue
        require(command is not None and offset % 2, "expected dispatch then public receipt")
        observation = [event.step, command, event.current, event.menu, event.aligned]
        prefix = combine(prefix, canonical(observation), event.pixels)
        yield dict(index=offset//2, step=event.step, command=list(command), prefix=prefix.hex(),
                   image=sha256(event.image).hexdigest(), state=event.current[0], level=event.current[1],
                   menu=list(event.menu), consecutive=event.aligned), event
        command = None
    require(command is None, "missing final reply")


@contextmanager
def writer(file):
    with file.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb",
                                                compresslevel=6, mtime=0) as stream:
        def append(row, flush=False):
            stream.write(canonical(row)+b"\n")
            if flush:
                stream.flush()
                raw.flush()
        yield append


def records(file):
    with gzip.open(file, "rb") as stream:
        for line in stream:
            require(line.endswith(b"\n"), "truncated record")
            yield json.loads(line)

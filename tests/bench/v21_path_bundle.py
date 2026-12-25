"""Archive only new commitments. Restore previously published root rows by verified digest."""

from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json
import shutil

from tests.bench.v21_path_freeze import anchor
from tests.bench.v21_unseen_protocol import canonical, digest, require


SHARED = {"frozen.tsv", "programs.tsv"}
INCLUDED = {"issued.jsonl.gz", "paths.tsv"}
SMALL = {"identity.json", "native.txt", "member-cap.txt", "conflicts.tsv", "stderr.log", "rebuild.tsv"}
SAVED = {"issued.jsonl.gz", "paths.tsv.gz", "metadata.json.gz"}


def verify(folder, ordered):
    manifest = json.loads((folder / "sealed.json").read_bytes())
    batch = manifest["source"]["batch"]
    ref = anchor(ordered, batch)
    require(not manifest["pilot"] and ref["captures"] == manifest["source"]["archives"], "not the complete batch")
    files = manifest["files"]
    require(files.keys() == SHARED | INCLUDED | SMALL and
            {p.name for p in folder.iterdir()} == set(files) | {"sealed.json"}, "unexpected signed files")
    for name, sign in files.items():
        source = folder / name
        require(source.stat().st_size == sign["bytes"] and digest(source) == sign["sha256"], "bad signature " + name)
    for name in SHARED:
        with gzip.open(ordered / batch / (name + ".gz"), "rb") as stream:
            require(sha256(stream.read()).hexdigest() == files[name]["sha256"], "changed published root")
    return batch


def save_gzip(path, body):
    with path.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=6) as out:
        if isinstance(body, bytes):
            out.write(body)
        else:
            shutil.copyfileobj(body, out)


def collect(ordered, source, dest):
    verify(source, ordered)
    dest.mkdir(parents=True, exist_ok=False)
    with (source / "paths.tsv").open("rb") as reader:
        save_gzip(dest / "paths.tsv.gz", reader)
    shutil.copyfile(source / "issued.jsonl.gz", dest / "issued.jsonl.gz")
    metadata = {k: (source / k).read_bytes().decode() for k in SMALL | {"sealed.json"}}
    save_gzip(dest / "metadata.json.gz", canonical(metadata) + b"\n")


def restore(ordered, source, dest):
    require({p.name for p in source.iterdir()} == SAVED, "missing compressed ledger")
    with gzip.open(source / "metadata.json.gz", "rb") as stream:
        records = json.load(stream)
    require(records.keys() == SMALL | {"sealed.json"}, "undeclared file name")
    batch = json.loads(records["sealed.json"])["source"]["batch"]
    anchor(ordered, batch)
    dest.mkdir(parents=True, exist_ok=False)
    for filename, contents in records.items():
        with (dest / filename).open("xb") as out:
            out.write(contents.encode())
    shutil.copyfile(source / "issued.jsonl.gz", dest / "issued.jsonl.gz")
    for name in SHARED | {"paths.tsv"}:
        root = ordered / batch if name in SHARED else source
        with gzip.open(root / (name + ".gz"), "rb") as stream, (dest / name).open("xb") as out:
            shutil.copyfileobj(stream, out)
    verify(dest, ordered)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("collect", "restore"))
    for field in ("ordered", "source", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    (collect if args.operation == "collect" else restore)(args.ordered, args.source, args.output)

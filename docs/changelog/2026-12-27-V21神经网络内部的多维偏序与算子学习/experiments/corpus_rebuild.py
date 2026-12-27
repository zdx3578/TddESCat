"""Rebuild the three byte corpora from pinned local mirrors. No network or extra packages."""
from argparse import ArgumentParser
from hashlib import sha1, sha256
import json
from pathlib import Path


def source_bytes(mirror, entry):
    parts = []
    for source in entry["ordered_files"]:
        path = (mirror / entry["repository"] / entry["commit"] / source["path"]).resolve()
        if not path.is_relative_to(mirror):
            raise ValueError(f"Source outside mirror: {path}")
        data = path.read_bytes()
        if len(data) != source["source_bytes"]:
            raise ValueError(f"Source byte count mismatch: {path}")
        header = f"blob {len(data)}\0".encode("ascii")
        if sha1(header + data).hexdigest() != source["git_blob"]:
            raise ValueError(f"Git blob mismatch: {path}")
        parts.append(data)
    return b"".join(parts)


def novel(data, opening, closing):
    begin = data.index(opening.encode("utf-8"))
    end = data.index(closing.encode("utf-8"), begin)
    return data[begin:end].replace(b"\r\n", b"\n").rstrip() + b"\n"


def rebuild(mirror, compare):
    manifest = json.loads(Path(__file__).with_name("corpus_sources.json").read_text(encoding="utf-8"))
    rebuilt, report = {}, {}
    for kind in ("book", "source", "zh"):
        entry = manifest[kind]
        name = entry["filename"]
        if name != f"corpus_{kind}.txt":
            raise ValueError(f"Unexpected destination: {name}")
        data = source_bytes(mirror, entry)
        if kind == "book":
            data = novel(data, "Chapter 1\r\n", "End of the Project Gutenberg EBook of Pride and Prejudice")
        elif kind == "zh":
            data = novel(data, "第一回：宴桃園豪傑三結義", "End of Project Gutenberg's Romance of the Three Kingdoms")
        stats = dict(bytes=len(data), sha256=sha256(data).hexdigest(),
                     alphabet_size=len(set(data)), max_byte=max(data))
        for field, value in stats.items():
            if entry[field] != value:
                raise ValueError(f"Result {field} mismatch: {name}")
        if compare is not None and (compare / name).read_bytes() != data:
            raise ValueError(f"Different bytes in local reference: {name}")
        rebuilt[name] = data
        report[name] = dict(**stats, verified_blobs=len(entry["ordered_files"]),
                            compared_to_reference=compare is not None)
    return rebuilt, report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mirror", type=Path, help="Root containing owner/repository/commit/path trees")
    parser.add_argument("--output", type=Path, help="Write verified files here without replacing existing data")
    parser.add_argument("--compare", type=Path, help="Also require exact matches with the existing corpora here")
    args = parser.parse_args()
    rebuilt, report = rebuild(args.mirror.resolve(), args.compare)
    if args.output is not None:
        args.output.mkdir(exist_ok=True, parents=True)
        pending = []
        for name, data in rebuilt.items():
            path = args.output / name
            if path.is_symlink() or (path.exists() and path.read_bytes() != data):
                raise FileExistsError(f"Refusing to replace {path}")
            if not path.exists():
                pending.append((path, data))
        for path, data in pending:
            with path.open("xb") as target:
                target.write(data)
            if path.read_bytes() != data:
                raise OSError(f"Write check failed: {path}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

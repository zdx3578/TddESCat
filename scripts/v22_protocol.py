"""Compile only the numeric transport contract. No proofs or decisions live here."""
from argparse import ArgumentParser
from dataclasses import dataclass
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path("gap/ActionCognition")
BEGIN = "# BEGIN generated from gap/ActionCognition/protocol.tsv"
END = "# END generated protocol"


@dataclass(frozen=True)
class Protocol:
    version: int
    authority: tuple[int, ...]
    operations: tuple[str, ...]
    # Limits on n (0 upper bound means unbounded), then a*n+b for
    # the first integer line. b=-1 means the header is the entire message.
    shapes: tuple[tuple[int, int, int, int], ...]


def integer(token, *, zero=False):
    if not re.fullmatch(r"[1-9][0-9]*", token) and not (zero and token == "0"):
        raise ValueError(f"invalid protocol integer {token!r}")
    return int(token)


def width(token):
    if token == "-":
        return 0, -1
    if token in ("n", "n+1"):
        return 1, int(token == "n+1")
    if token.endswith("*n"):
        return integer(token[:-2]), 0
    return 0, integer(token)


def parse(source):
    version, authority, fields, *rows = source.splitlines()
    if (not version.startswith("version\t") or not authority.startswith("authority\t") or
            fields != "id\tname\tminimum\tmaximum\tfirst_line"):
        raise ValueError("invalid protocol columns")
    modes = tuple(map(integer, authority.split("\t", 1)[1].split(",")))
    names, shapes = [], []
    for index, row in enumerate(rows, 1):
        key, tag, low, high, line = row.split("\t")
        if integer(key) != index or not re.fullmatch("[a-z]+(_[a-z]+)*", tag) or tag in names:
            raise ValueError(f"invalid protocol order or label at {index}")
        minimum = integer(low, zero=True)
        maximum = 0 if high == "*" else integer(high)
        if maximum and minimum > maximum:
            raise ValueError("empty protocol domain")
        names.append(tag)
        shapes.append((minimum, maximum, *width(line)))
    if "authority" not in names or shapes[names.index("authority")][2:] != (0, 1):
        raise ValueError("missing transaction selector")
    return Protocol(integer(version.split("\t", 1)[1]), modes, tuple(names), tuple(shapes))


def declaration(spec):
    def compact(values):
        return json.dumps(values, separators=(",", ":"))

    names, shapes, modes = map(compact, (spec.operations, spec.shapes, spec.authority))
    return {
        PACKAGE/"bin/serve.g": [
            f"    version:={spec.version};", f"    ops:={names};", f"    shapes:={shapes};"],
        PACKAGE/"gap/Transactions.gi": [f'BindGlobal("ACTransactionWidths",{modes});'],
        Path("julia/TddESCat/src/ActionTransport.jl"): [
            f"const ACTION_PROTOCOL={spec.version}",
            f"const ACTION_OPERATIONS=({names[1:-1]},)",
            "const ACTION_SHAPES=(" + ",".join(compact(row).translate(str.maketrans("[]", "()"))
                                                for row in spec.shapes) + ",)",
            f"const ACTION_AUTHORITY_WIDTHS=({modes[1:-1]},)"],
        Path("scripts/v21_action_category.py"): [
            f"ACTION_PROTOCOL = {spec.version}",
            f"ACTION_OPERATIONS = {json.dumps(spec.operations)}",
            f"ACTION_SHAPES = {spec.shapes!r}",
            f"ACTION_AUTHORITY_WIDTHS = {spec.authority!r}"]}


def handlers(body, spec):
    """Ensure the handwritten decoder binds every label, including grouped cases."""
    dispatch = body.split("ACRequest := function(", 1)[1].split("\nend;", 1)[0]
    seen = []
    for branch in re.split(r"^    (?:el)?if op", dispatch, flags=re.M)[1:]:
        condition, _, code = branch.partition(" then")
        tags = re.findall(r'"([a-z_]+)"', condition)
        if not tags or any(tag not in spec.operations for tag in tags):
            raise ValueError("unregistered handler")
        seen.extend(tags)
        sizes = {spec.shapes[spec.operations.index(tag)][2:] for tag in tags}
        read = re.search(r"ACRead(?:Group)?\(stream,([^)]+)\)", code)
        if len(sizes) != 1 or (read is None) != (sizes == {(0, -1)}) or (
                read and read[1].split(",")[-1] != "initial"):
            raise ValueError(f"unbound input shape for {tags}")
    if sorted(seen) != sorted(spec.operations):
        raise ValueError("absent or duplicate protocol handler")


def generate(root=ROOT, *, write=False):
    spec = parse((root/PACKAGE/"protocol.tsv").read_text())
    handlers((root/PACKAGE/"bin/serve.g").read_text(), spec)
    changes = {}
    for relative, lines in declaration(spec).items():
        path = root/relative
        raw = path.read_text()
        if raw.count(BEGIN) != 1 or raw.count(END) != 1 or raw.index(END) < raw.index(BEGIN):
            raise ValueError(f"missing declaration region in {path}")
        updated = raw.split(BEGIN)[0]+"\n".join([BEGIN, *lines, END])+raw.split(END)[1]
        if raw != updated:
            changes[path] = updated
    if changes and not write:
        raise ValueError("stale protocol bindings: "+", ".join(str(p) for p in changes))
    for path, data in changes.items():
        path.write_text(data)
    return spec


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write", action="store_true")
    group.add_argument("--check", action="store_true")
    contract = generate(write=parser.parse_args().write)
    print(contract.version, len(contract.operations), len(contract.authority))

"""Replay the actual native member certificates in the checked finite domain."""
from argparse import ArgumentParser
from collections import Counter
import gzip
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import os
import subprocess

from scripts.v22_member_quotients import solve
from scripts.v22_operational import require

ROOT = Path(__file__).resolve().parents[2]


def sequence(values):
    return ";".join(",".join(map(str, x)) if isinstance(x, (list, tuple)) else str(x) for x in values)


def wire(q, p):
    require(type(q) is type(p) is dict and q.keys() == {"width", "pairs", "excluded"}
            and p.keys() == {"projection", "forest", "allowed", "blocked"}
            and type(q["width"]) is int and q["width"] > 0, "unexpected native shape")
    for col in (q["excluded"], p["projection"], p["forest"], p["allowed"]):
        require(type(col) in (tuple, list) and all(type(x) is int for x in col), "noninteger class data")
    for col in (q["pairs"], p["blocked"]):
        require(type(col) in (tuple, list) and all(type(row) in (tuple, list) and len(row) == 2 and
                all(type(x) is int for x in row) for row in col), "invalid pair data")
    return "|".join([str(q["width"]), sequence(q["pairs"]), sequence(q["excluded"]), sequence(p["projection"]),
                     sequence(p["forest"]), sequence(p["allowed"]), sequence(p["blocked"])])


def examples():
    for n in range(1, 6):
        pairs = list(combinations(range(1, n+1), 2))
        for mask in range(1 << len(pairs)):
            edges = [p for i, p in enumerate(pairs) if mask & (1 << i)]
            q = dict(width=n, pairs=edges, excluded=[n] if mask % 2 else [])
            yield wire(q, solve(**q)), True
    yield "5|1,4;2,3;3,4|5;5|1;1;1;1;2|1;2;3|1|2,5", True
    yield "3|2,2;2,3;3,2;1,1|2;1|1;2;2|2||1,1;2,2", True
    for bad in (
        "4|1,4;2,3;3,4||1;2;2;1|1;2|1;2|",  # skeletal split
        "3|1,2||1;1;1|1|1|",  # unsupported merger, even though it commutes
        "4|1,4;2,3;3,4||1;1;1;1|1;2|1|",
        "4|1,4;2,3;3,4||1;1;1;1|2;1;3|1|",
        "4|1,4;2,3;3,4||1;1;1;1|1;2;4|1|",
        "2|1,2|1|1;1|1|1|",
        "2|1,2|2;1|1;1|1||1,1",
        "2|1,2|2;1|1;1|1||",
        "2|||2;1||1;2|",
        "2|1,3||1;2||1;2|",
        "2|1,2||1;1|1|1;1|",
        "1|0,1||1||1|",
        "1|||1||1||",
        "1|1,1||1|1|1|",
        "1|1,1||1;1||1|",
        "1|||1|||",
        "0||||||",
    ):
        yield bad, False


EVIDENCE = {
    50: (1235, 964, "ec453f4dc8e5a2320dcf3a56f86948f0c2032aacbd323cf6f775be19afccded8"),
    300: (6954, 5582, "d429324fbebb1df8e2b5bc6cf05e10453e25f4e296a09d3683de5b75bb1e0400"),
}


def replay(path, limit):
    # These inputs carry the actual projection, the original equation indices,
    # the allowed classes and the first excluded representative of every ban.
    binding = sha256()
    with gzip.open(path, "rt") as f:
        rows = cases = 0
        for line in f:
            row = json.loads(line)
            rows += 1
            requests = [(v["step"], v["alphabet"], wire(v["request"], v["proof"])) for v in row["records"]]
            bound = [row["game"], row["serial"], row["command"], requests]
            binding.update((json.dumps(bound, separators=(",", ":"))+"\n").encode())
            for _, _, value in requests:
                cases += 1
                yield value
    require((rows, cases, binding.hexdigest()) == EVIDENCE[limit], "changed native evidence")


def check(exe, out, batches):
    out.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, LEAN_PATH=str(out.resolve()))

    def lean(*args, stdin=None):
        return subprocess.run([exe, *args], cwd=ROOT, env=env, input=stdin, text=True,
                              capture_output=True, check=True).stdout

    sources = ["lean/MemberQuotient.lean", "tests/lean/MemberQuotient.lean", "lean/MemberCheck.lean"]
    lean("-o", out.resolve()/"MemberQuotient.olean", sources[0])
    axioms = lean(sources[1])
    required = ("Path.equal kernel universal union_of_fibres select_classes one_fibre all_minimal "
                "forest_sound checked forced reject_split accept_one exact_exclusion checked_minimal "
                "minimal_iff_same free_iff_separate distinct_roles deletion_impossible paired_deletions").split()
    names = [line.partition(" ")[0] for line in axioms.splitlines()]
    require(names == [f"'MemberQuotient.{name}'" for name in required] and "sorry" not in axioms,
            "incomplete Lean audit")
    (out/"axioms.txt").write_text(axioms)
    entries = dict(examples())
    controls = Counter(entries.values())
    require(controls == {True: 1101, False: 17}, "changed controls")
    counts = {}
    witnesses = set()
    for name, records in batches:
        data = list(records)
        counts[name] = dict(instances=len(data), distinct=len(set(data)))
        for row in data:
            require(entries.setdefault(row, True), "corrupted native answer")
        witnesses.update(data)
    queries = "".join(s+"\n" for s in entries)
    replies = lean("--run", sources[2], stdin=queries)
    (out/"queries.txt").write_text(queries)
    (out/"answers.txt").write_text(replies)
    require(replies.splitlines() == ["accepted" if valid else "rejected" for valid in entries.values()],
            "certificate check failed")
    result = dict(version=lean("--version").strip(), controls=dict(controls), archive=counts,
                  native_distinct=len(witnesses), checks=len(entries),
                  digests={k: sha256((ROOT/k).read_bytes()).hexdigest() for k in sources},
                  evidence=sha256((queries+replies).encode()).hexdigest())
    (out/"review.json").write_text(json.dumps(result, sort_keys=True)+"\n")
    return result


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--lean", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--long", type=Path, required=True)
    parser.add_argument("--short", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(check(args.lean.resolve(), args.output,
                           [("long", replay(args.long, 300)), ("short", replay(args.short, 50))]),
                     sort_keys=True))

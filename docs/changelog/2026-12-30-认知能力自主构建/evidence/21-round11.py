"""Recompute the pinned R11 supplement from the two hosts' retained logs."""

import hashlib
import json
import re
import sys
from pathlib import Path

if not __debug__:
    raise SystemExit("This check requires Python assertions")
m = Path(sys.argv[1])
E = m / "round11"


def get(path):
    return json.loads((E / path).read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


stages = {p.parent.name[4:]: get(p)["summary"] for p in E.glob("r11-*/status.json")}
build = "6863a8f51db69f175b6e9803cd818c16ac7cc235"
suffices = (
    "regression",
    "replay",
    "readers",
    "derived",
    "constructions",
    "refine",
    "methods",
)
status = {}
cursor = 0
for name in suffices:
    root = E / ("r11-" + name)
    x = get(root / "status.json")
    src = get(root / "manifest.json")
    assert x["complete"] is True and x["stage"] == src["stage"] == name
    assert src["verifier"]["commit"] == build and src["verifier"]["dirty"] is False
    assert cursor < x["started_ns"] < x["ended_ns"]
    assert sha(root / "manifest.json") == x["manifest"]
    status[name] = dict(
        manifest=x["manifest"],
        status=sha(root / "status.json"),
        start=x["started_ns"],
        end=x["ended_ns"],
        workers=x["workers"],
        seconds=round((x["ended_ns"] - x["started_ns"]) / 1e9, 3),
    )
    cursor = x["ended_ns"]
reg = stages["regression"]
d = E / "m1/r11-paired"
raw = d / "unittest.log"
assert sha(raw) == "d96c41bd0d6098070c9fd01a19c2189ec447e253ad50aa88530d41ebbfd2bd1b"
lines = raw.read_text().splitlines()
skipped = {
    x.split(" (", 1)[1].split(") ... skipped ")[0]: x.split(") ... skipped ")[1]
    for x in lines
    if ") ... skipped " in x
}
assert (
    len(skipped) == reg["python"]["skipped"] == 187 and lines[-1] == "OK (skipped=187)"
)
others = {}
seen = set()
for path in [
    d / "all-receipts.log",
    d / "review01.log",
    d / "gap-history.log",
    E / "r11-regression/v22_round_audit.log",
    m / "r11-local-proof.log",
    *(
        m / "r11-local" / n
        for n in [
            "domain-01.log",
            "open-02-python.log",
            "effect-01-python.log",
            "lift01-python.log",
        ]
    ),
]:
    log = path.read_text()
    found = set(
        re.findall(
            r"^[^\n]+? \((?:tests\.python\.)?(test_\w+\.\w+\.\w+)\) \.\.\. ok$",
            log,
            re.M,
        )
    )
    ok = found & set(skipped)
    assert "\nOK" in log and not any(
        key in log for key in ("FAILED (", "ERROR: ", "FAIL: ")
    ), path
    print(path.name, len(ok), len(ok - seen))
    others[str(path.relative_to(m))] = dict(
        sha256=sha(path), count=len(ok - seen), matched=sorted(ok - seen)
    )
    seen |= ok
missing = {key: skipped[key] for key in sorted(set(skipped) - seen)}
assert len(seen) == 136 and len(missing) == 51
assert sum(k.startswith("test_v18_darwin_service.") for k in missing) == 3
isolated = get("r11-isolation-01.json")
history = get("r11-history-01.json")
review = get("audit/r11/chain-r4/review.json")
lib = get("audit/r11/chain-r4/capabilities.json")
z = get("r11-structural-01.json")
assert (
    review["build"]
    == isolated["commit"]
    == history["authority"]["commit"]
    == z["stage"]["build"]
    == build
)
assert not review["issues"] and review["reference"] == z["finite"]
assert review["artifacts"]["capabilities.json"] == sha(
    E / "audit/r11/chain-r4/capabilities.json"
)
assert len(lib["items"]) == 78 and len(set(x["group"] for x in lib["items"])) == 6
assert [q["id"] for q in lib["workplan"]["categories"]] == [
    f"{i:02}" for i in range(1, 21)
]
cross = {}
for entry in lib["workplan"]["categories"]:
    tasks = [x for x in lib["items"] if entry["id"] in x["work"]["categories"]]
    assert entry["check"] and sorted(entry["tasks"]) == sorted(
        int(x["id"]) for x in tasks
    )
    cross[entry["id"]] = dict(
        name=entry["name"],
        tasks=entry["tasks"],
        check=entry["check"],
        reported_support={
            k: sum(int(bool(x["observed"][k])) for x in tasks)
            for k in lib["summary"]["observed"]
        },
    )
print(
    "memberships",
    sum(len(x["tasks"]) for x in cross.values()),
    "distinct",
    len(set(n for x in cross.values() for n in x["tasks"])),
)
counts = history["all"]["counts"]
result = dict(
    build=build,
    plan=z["plan"],
    stages=status,
    regression=dict(
        files=len(reg["julia"]),
        julia=sum(reg["julia"].values()),
        gap=reg["gap"],
        python=reg["python"]["discovered"],
        skipped=len(skipped),
        supplementary=others,
        open=missing,
    ),
    categories=cross,
    structural=review["structural_counts"],
    sections=z["counts"],
    counts=lib["summary"],
    finite=z["finite"],
    matching=stages["replay"]["common"],
    trials={
        k: dict(
            scheduled=isolated[k]["scheduled"],
            tested=isolated[k]["tested"],
            judgments=isolated[k]["counted"],
            withdrawal=[r["status"] for r in isolated[k]["removal"]],
        )
        for k in ("readers", "derived", "refine")
    },
    refine=stages["refine"]["counts"],
    after_third={k: v for k, v in counts.items() if k.startswith("after_third")},
    withheld=review["pending"],
)
print(
    result["structural"],
    result["sections"],
    result["refine"],
    len(json.dumps(result)),
    result["counts"]["observed"],
)

result["unassigned"] = [
    dict(id=x["id"], name=x["name"], group=x["group"])
    for x in lib["items"]
    if not x["work"]["categories"]
]
assert len(result["unassigned"]) == 25
result["sources"] = {
    str(f.relative_to(E)): sha(f)
    for f in (E / row.split()[1] for row in (E / "SHA256SUMS").read_text().splitlines())
}
for line in (E / "SHA256SUMS").read_text().splitlines():
    expected, filename = line.split()
    assert result["sources"][filename] == expected
print(json.dumps(dict(summary=lib["summary"]["observed"], unknown=len(missing))))
out = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
if len(sys.argv) > 2:
    path = Path(sys.argv[2])
    with path.open("x") as stream:
        stream.write(out)
else:
    assert json.loads(Path(__file__).with_suffix(".json").read_bytes()) == result

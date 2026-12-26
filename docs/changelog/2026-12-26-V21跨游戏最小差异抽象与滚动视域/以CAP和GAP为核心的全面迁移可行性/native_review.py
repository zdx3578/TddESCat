"""只读装入锁定的两个原生函数，逐项比对返回值。仅使用标准库与 GAP、CAP。"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from subprocess import run
from tempfile import TemporaryDirectory
import tomllib
from finite_review import review, require


SOURCE = {
    "ActionCategories.g": ("ActionServe", "e129bc55c4ffa3bb071b547a694b62cf5be04593f596d0893b955be2fc382f88"),
    "ActionQuotients.g": ("QuotientServe", "c76390c56604deeb49404ab99557fd8eeeb2e39f3add03fc6046917259c46416"),
}


def dense(rows):
    codes = {}
    return [codes.setdefault(value, len(codes)+1) for value in rows]


def cases(columns):
    def labels(*fields):
        return dense(zip(*(columns[field] for field in fields), strict=True))
    visible = ("scope", "command", "frame")
    starts = {"action": ("scope",), "command": ("scope", "command"), "visible": visible}
    for name, fields in starts.items():
        for use in ("net", "ordered", "ordered_successor"):
            reads = labels("net" if use == "net" else "ordered")
            successors = labels("successor") if use == "ordered_successor" else [1]*len(reads)
            yield name+"_"+use, labels(*fields), reads, successors
    for extra in (("previous",), ("recent_size",), ("previous", "recent_size"), ("visit",)):
        yield "+".join(extra), labels(*visible, *extra), labels("ordered"), labels("successor")
    yield "single", [1], [1], [1]
    yield "all_conflict", [1,1,2,2], [1,2,2,2], [1,1,1,2]
    yield "renamed", [2,1,2,1], [1,2,1,2], [2,2,2,2]


def verify(record, line):
    name, keys, reads, successors, answers = record
    size = len(keys)
    fields = [int(field) for field in line.split()[1:]]
    members = defaultdict(list)
    reps = {}
    owners = []
    for position, (key, answer) in enumerate(zip(keys,answers,strict=True), 1):
        owners.append(reps.setdefault((key,answer),position))
        members[key].append(position)
    conflicts = {key for key, rows in members.items() if len({answers[row-1] for row in rows})>1}
    expected = [len(members), len(reps), size-len(set(zip(keys, reads))), len(conflicts)]
    flags = [int(key in conflicts) for key in keys]
    support = [row for row, failed in enumerate(flags, 1) if not failed]
    head = expected + owners + flags + [len(support)] + support + [answers[row-1] for row in support]
    require(fields[:len(head)] == head, name+" projection or partial action")
    tail = fields[len(head):]
    require(len(tail) == 2*len(conflicts), name+" witness size")
    found = set()
    for left, right in zip(tail[::2],tail[1::2],strict=True):
        require(1 <= left < right <= size and keys[left-1] == keys[right-1]
                and answers[left-1] != answers[right-1], name+" counterexample")
        found.add(keys[left-1])
    require(found == conflicts, name+" missing witness")
    return dict(rows=size, groups=len(members), conflicts=len(conflicts), retained=len(support))


def main(options):
    config = tomllib.loads(options.config.read_text())
    wanted = [config["versions"][key] for key in ("gap","cap","finsets_for_cap")]
    code = []
    for filename,(entry,expected) in SOURCE.items():
        source = (options.source / filename).read_bytes()
        require(sha256(source).hexdigest() == expected, "source drift "+filename)
        prefix, marker, closing = source.decode().partition("\n"+entry+"();")
        require(marker and closing.strip()=="QUIT_GAP(0);", "unexpected entry")
        code.append(prefix)
    code.append(Path(__file__).with_suffix(".g").read_text())
    columns = {}
    review(options.archive, columns)
    jobs = []
    for name, keys, reads, successors in cases(columns):
        answers = dense(zip(reads, successors, strict=True))
        if options.per_game and len(keys) == len(columns["name"]):
            rows_by_game = defaultdict(list)
            for index, (game, step) in enumerate(columns["name"]):
                rows_by_game[game].append(index)
            for game, indices in rows_by_game.items():
                jobs.append((name+"_"+game, *(dense(column[row] for row in indices)
                     for column in (keys,reads,successors,answers))))
        else:
            jobs.append((name,keys,reads,successors,answers))
    data = [str(len(jobs))]
    for _,keys,reads,successors,answers in jobs:
        data.append(str(len(keys)))
        data.extend(" ".join(map(str,column)) for column in (keys,reads,successors,answers))
    with TemporaryDirectory() as folder:
        program = Path(folder) / "Review.g"
        program.write_text("\n".join(code))
        command = [config["executable"], "-l", ";".join(config["package_roots"]),
                   "-b","-q","-r","-A","--quitonbreak","--alwaystrace",str(program)]
        outcome = run(command,input="\n".join(data)+"\n",text=True,check=True,capture_output=True)
    lines = outcome.stdout.splitlines()
    require(not outcome.stderr and lines[0].split()==["versions",*wanted], "version or startup")
    require(lines[1].startswith("packages "), "package list")
    packages = dict(pair.split("=") for pair in lines[1].split()[1:])
    checks = [line for line in lines if line.startswith("review ")]
    results = {record[0]: verify(record,line) for record,line in zip(jobs,checks,strict=True)}
    timings = defaultdict(list)
    for line in lines[2+len(jobs):]:
        tag, index, elapsed = line.split()
        require(tag=="timing" and index in ("1","2","3"), "timing record")
        timings[{"1":"separate","2":"shared","3":"factor_only"}[index]].append(int(elapsed))
    require(len(timings)==3 and all(len(values)==6 for values in timings.values()), "timing count")
    return dict(versions=wanted, packages=packages, per_game=options.per_game,verified=results, cpu_ms=timings,
                median_ms={name:median(values) for name,values in timings.items()},
                archive_sha256=sha256((options.archive/"summary.json").read_bytes()).hexdigest())


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("source","archive","config"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--per-game", action="store_true")
    print(json.dumps(main(parser.parse_args()), indent=2,sort_keys=True))

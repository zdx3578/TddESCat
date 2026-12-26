"""Replay original public learning jobs and check the complete semantic round chain."""
import argparse
import hashlib
import json
import os
import re
import resource
import shutil
import subprocess
import time
from pathlib import Path

from tddesc_tools.stitch import Contracts, build_identity, frozen_search_job, verified_search_exit

REPO = Path(__file__).resolve().parents[2]
LIMIT = 6442450944


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        stream.write("\n")


def rounds(directory):
    keys = []
    pops = 0
    for n, file in enumerate(sorted(directory.glob("round-*/result.json")), 1):
        body = read(file)
        require(body["round_index"] == n and body["round_committed"] is True, file)
        pops += body.pop("round_metrics")["heap_pops"]
        for transient in ("parent_checkpoint_sha256", "input_sha256"):
            body.pop(transient)
        keys.append(digest(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()))
    return keys, pops


def verify(root, source, name, contracts, pin):
    job = root / name
    frozen = frozen_search_job(job, job / "input", contracts)
    original = frozen_search_job(source.parent, source, contracts)[0]
    require({**original["engine_pin"], **pin} == frozen[0]["engine_pin"], name)
    require({**original, "engine_pin": frozen[0]["engine_pin"]} == frozen[0], name)
    output = job / "output"
    code, reason = verified_search_exit(job, output, frozen, contracts)
    summary = read(output / "learning-summary.json")
    usage = read(job / "usage.json")
    keys, pops = rounds(output)
    require((code, len(keys), pops) == (usage["exit"], summary["search_rounds"], summary["total_heap_pops"]), name)
    require(code in (0, 10) and summary["fixed_point"] is (code == 0), name)
    require(summary["fixed_point"] is original["input_scope_complete"], name)
    log = (job / "worker.log").read_text()
    return dict(sha256=frozen[1], results=keys, definitions=summary["accepted_definitions"], code=code,
                termination=reason, pops=pops, checkpoint=summary["last_checkpoint"]["sha256"],
                exclusions=sum(map(int, re.findall(r"single-use exclusions since start or resume: (\d+)", log))),
                rss_kib=usage["rss_kb"], seconds=usage["seconds"])


def case_names(items):
    for key in sorted(items):
        require(re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]*", key), key)
        yield key


def archive(args, pin, contracts):
    dest = args.output
    cases = read(args.results / "cases.json")
    reviews = {}
    for line in args.review.read_text().splitlines():
        name, raw, count, defs, checkpoint = line.split("\t")
        require(name not in reviews, name)
        reviews[name] = (raw, int(count), int(defs), checkpoint)
    require(reviews.keys() == cases.keys(), "Julia review scope")
    dest.mkdir(parents=True)
    index = {}
    for name in case_names(cases):
        entry = cases[name]
        source = Path(entry["source"])
        status = source.parent / "worker-status.json"
        require(digest(status.read_bytes()) == entry["old_status"] and
                digest((source / "manifest.json").read_bytes()) == entry["original"], name)
        state = read(status)
        old = state["process_exit_code"]
        require(old == entry["prior"] and state["hard_memory_bytes"] == entry["limit"] == LIMIT, name)
        result = verify(args.results, source, name, contracts, pin)
        keys = result["results"]
        require(reviews[name] == (result["sha256"], len(keys), result["definitions"], result["checkpoint"]), name)
        previous, pops = rounds(source.parent / "output")
        require(previous == keys[:len(previous)], name)
        log = (source.parent / "output.worker.log").read_text()
        rss = re.search(r"Maximum resident set size \(kbytes\): (\d+)", log)
        if old == 134:
            require("memory allocation of " in log and "bytes failed" in log, name)
        else:
            require(old == result["code"] and previous == keys, name)
            prior = frozen_search_job(source.parent, source, contracts)
            require(verified_search_exit(source.parent, source.parent / "output", prior, contracts)[0] == old, name)
        require(all(f.is_file() and not f.is_symlink() and b"/home/" not in f.read_bytes()
                    for f in source.iterdir()), name)
        shutil.copytree(source, dest / name / "input")
        index[name] = dict(original=entry["original"], old_status=entry["old_status"], old_code=old,
                           old_rounds=len(previous), old_pops=pops, old_seconds=state["wall_seconds"],
                           old_rss_kib=int(rss[1]) if rss else None, **result)
    write(dest / "cases.json", index)
    write(dest / "pin.json", pin)
    for code in (0, 10, 134):
        rows = [job for job in index.values() if job["old_code"] == code]
        print(code, len(rows), {key: round(sum(job[key] for job in rows), 3) for key in
              ("old_rounds", "old_pops", "pops", "exclusions", "definitions", "old_seconds", "seconds")},
              "rounds", sum(len(job["results"]) for job in rows),
              "peak KiB", max((job["old_rss_kib"] or 0 for job in rows), default=0),
              max((job["rss_kib"] for job in rows), default=0))

def restrict_memory():
    resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def replay(args, pin, contracts):
    cases = read(args.archive / "cases.json")
    require(pin["build_sha256"] == read(args.archive / "pin.json")["build_sha256"], "different sources")
    args.output.mkdir(parents=True)
    results = {}
    for name in case_names(cases):
        source = args.archive / name / "input"
        require(digest((source / "manifest.json").read_bytes()) == cases[name]["original"], name)
        frozen_search_job(source.parent, source, contracts)
        job = args.output / name
        target = job / "input"
        shutil.copytree(source, target)
        manifest = target / "manifest.json"
        request = read(manifest)
        request["engine_pin"].update(pin)
        manifest.write_text(json.dumps(request, sort_keys=True, separators=(",", ":")))
        output = job / "output"
        output.mkdir()
        start = time.monotonic()
        with (job / "worker.log").open("xb") as log:
            with subprocess.Popen([args.worker, "--manifest", manifest, "--output", output],
                                  stdout=log, stderr=subprocess.STDOUT, preexec_fn=restrict_memory) as proc:
                _, status, stats = os.wait4(proc.pid, 0)
                proc.returncode = os.waitstatus_to_exitcode(status)
        write(job / "usage.json", {"exit": proc.returncode, "rss_kb": stats.ru_maxrss,
                                    "seconds": time.monotonic() - start})
        result = verify(args.output, source, name, contracts, pin)
        for key in ("code", "termination", "results", "definitions"):
            require(result[key] == cases[name][key], (name, key))
        results[name] = result
    write(args.output / "cases.json", results)
    print(len(results), sum(len(row["results"]) for row in results.values()), "verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--archive", type=Path)
    mode.add_argument("--results", type=Path)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    args.worker = args.worker.resolve()
    args.output = args.output.absolute()
    pin = build_identity(REPO, args.worker)
    contracts = Contracts(REPO / "protocol")
    if args.results:
        require(args.review, "Julia review required")
        archive(args, pin, contracts)
    else:
        args.archive = args.archive.absolute()
        replay(args, pin, contracts)

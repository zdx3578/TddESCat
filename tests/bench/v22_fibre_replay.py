"""Exercise production without issuing an SDK command or loading an answer column."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require
from tests.bench.v22_branch_audit import IDENTITY, RECORD, root_identity
from tests.bench.v22_branch_extension import REPORT
from tests.bench.v22_branch_outcomes import check, rolls
from tests.bench.v22_fibre_stream import Production,worker
from tests.bench.v22_ordered_panel import encode
from tests.bench.v22_unpaid_questions import ARCHIVE


def record(source,game,through):
    root = source/"summary.json"
    require(file_digest(root)==ARCHIVE,"different history source")
    manifest = json.loads(root.read_bytes())
    raw = source/(game+".json.gz")
    require(file_digest(raw)==manifest["included"][game]["records"],"different episode")
    with gzip.open(raw) as f:
        for step in json.load(f):
            if step["sequence"]<=through:
                yield step


def commands(prefix,game,spec):
    report = prefix/"report.json"
    require(file_digest(report)==REPORT,"different development capture")
    manifest = json.loads(report.read_bytes())
    require(file_digest(prefix/(game+".json"))==manifest["games"][game],"different episode reference")
    check(game,prefix,spec,spec["cohort"].index(game))
    with gzip.open(prefix/(game+".jsonl.gz")) as f:
        for step,dispatch,raw,paid in rolls(map(json.loads,f)):
            receipt = paid["closed"]["paid"] if step else paid
            yield dict(sequence=step,command=dispatch["command"],response=raw,event=receipt["event"],
                       group=receipt.get("group"))


def apply(machine,game,source,key,folder):
    counts = Counter()
    origin = None
    trace = folder/(game+".jsonl.gz")
    with gzip.open(trace,"xb",compresslevel=2) as out:
        for row in source:
            cmd,event,seq = row["command"],row["event"],row["sequence"]
            def save(label,body):
                out.write(encode(dict(seq=seq,kind=label,value=body)).encode()+b"\n")
            if not cmd[0]:
                opening = machine.start(game,key,64 if machine.sequence is None else machine.sequence+1,
                                        event,row["response"])
                save("opening",opening)
                counts["resets"] += 1
                continue
            issue = machine.offer(cmd)
            p = issue["plan"]["fibre"]
            save("issue",issue)
            closed = machine.pay(event,row["group"],row["response"])
            q = closed["paid"]["fibre"]
            save("settled",closed)
            counts["actions"] += 1
            counts["calls"] += len(p["calls"])
            counts["probes"] += len(p["probes"])
            counts["revisions"] += len(q["revisions"])
            counts["groups"] += int(any(v["actual"] is not None for v in q["uses"]))
            counts.update(v["status"] for v in q["uses"])
            if q["publication"]:
                f = machine.live.fibre
                source = f.teachers
                (folder/"teachers.json").write_text(encode(source)+"\n")
                origin = dict(q["publication"],seq=seq,through=machine.sequence,event=event,
                              inputs=[dict(test=v["test"],role=v["role"],events=v["origins"]["events"]) for v in source],
                              roots=sorted(f.dependencies))
            if p["calls"] or p["probes"]:
                print(game,seq,len(p["probes"]),len(p["calls"]),len(q["revisions"]),flush=True)
    print("summary",game,dict(counts),"pool",len(machine.live.fibre.pool),flush=True)
    return dict(counts=counts,publication=origin,trace=file_digest(trace))


def run(source,prefix,folder,*,autonomous):
    folder.mkdir(exist_ok=False)
    spec = json.loads(RECORD.read_bytes())
    require(file_digest(RECORD)==IDENTITY and len(root_identity())>=2,"unverified program sources")
    route = dict(autonomous=autonomous,authority=False,method_protocol=8,episodes={},withdrawals={})
    with worker(folder) as submit:
        if autonomous:
            machine = Production(submit)
            for w in spec["proofs"][:2]:
                game,through,_,_,_ = w["spec"]
                route["episodes"][game] = apply(machine,game,record(source,game,through),ARCHIVE,folder)
            for game in (spec["cohort"][0],spec["cohort"][-2]):
                route["episodes"][game] = apply(machine,game,commands(prefix,game,spec),REPORT,folder)
            route["withdrawals"]["all"] = machine.close()
        else:
            for game in spec["cohort"]:
                machine = Production(submit,[w["source"] for w in spec["proofs"][:2]])
                route["episodes"][game] = apply(machine,game,commands(prefix,game,spec),REPORT,folder)
                route["withdrawals"][game] = machine.close()
    output = folder/"report.json"
    output.write_text(encode(route)+"\n")
    print("report",file_digest(output),flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source","prefix","folder"):
        p.add_argument(name,type=Path)
    p.add_argument("--autonomous",action="store_true")
    run(**vars(p.parse_args()))

"""Cold reconstruction from the two original development streams and all real test decisions."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_fibre_runtime import lesson
from scripts.v22_operational import digest, require
from tests.bench.v22_branch_audit import IDENTITY, RECORD, root_identity
from tests.bench.v22_branch_extension import REPORT
from tests.bench.v22_fibre_controls import Controls
from tests.bench.v22_fibre_replay import commands,record
from tests.bench.v22_fibre_stream import Production
from tests.bench.v22_ordered_panel import encode
from tests.bench.v22_unpaid_questions import ARCHIVE


def histories(source,prefix):
    require(file_digest(RECORD)==IDENTITY and len(root_identity())>=2,"changed historical basis")
    spec = json.loads(RECORD.read_bytes())
    for w in spec["proofs"][:2]:
        game,through,_,_,_ = w["spec"]
        yield game,record(source,game,through),ARCHIVE
    for game in (spec["cohort"][0],spec["cohort"][-2]):
        yield game,commands(prefix,game,spec),REPORT


def collect(folder,source,prefix,out,*,through_teachers=False):
    out.mkdir(exist_ok=False)
    traces = {}
    episodes = []
    counts = Counter()
    teacher_record = None
    def reply(q):
        expected = dict(start="opening",reset="opening",issue="issue",pay="settled")[q["op"]]
        row = json.loads(next(stream))
        require(row["seq"]==seq and row["kind"]==expected,"late settlement or mismatched issue")
        return row["value"]
    live = Production(reply)
    controls = Controls([])
    for game,rows,ref in histories(source,prefix):
        if through_teachers and ref!=ARCHIVE:
            break
        path = folder/(game+".jsonl.gz")
        traces[game] = file_digest(path)
        body = dict(game=game,ref=ref,steps=0)
        with gzip.open(path) as stream:
            for row in rows:
                seq,event,cmd = row["sequence"],row["event"],row["command"]
                if not cmd[0]:
                    live.start(game,ref,64 if live.sequence is None else live.sequence+1,event,row["response"])
                    continue
                proposal = live.offer(cmd)
                controls.offer(live,proposal)
                receipt = live.pay(event,row["group"],row["response"])
                controls.settle(live,receipt)
                p = proposal["plan"]["fibre"]
                paid = receipt["paid"]["fibre"]
                counts["probes"] += len(p["probes"])
                counts["commands"] += 1
                counts["publications"] += int(bool(paid["publication"]))
                body["steps"] += 1
                if paid["publication"]:
                    require(teacher_record is None and ref==ARCHIVE,"repeated or later teaching")
                    teachers = live.live.fibre.teachers
                    require(len(teachers)==2 and len({x["role"] for x in teachers})==2,"no cross-role induction")
                    proof_inputs = [lesson(w) for w in teachers]
                    require(not set(proof_inputs[0]["roots"]).intersection(proof_inputs[1]["roots"]),
                            "teaching supports overlap")
                    teacher_record = dict(through=live.sequence,issued=seq,source=paid["publication"],
                                          game=game,teachers=teachers,episodes=dict(traces))
                    (out/"teachers.json").write_text(encode(teacher_record)+"\n")
            require(not next(stream,None),"extra native receipt")
        episodes.append(body)
        print(game,body["steps"],len(live.live.fibre.pool),len(live.live.fibre.terms),flush=True)
    require(teacher_record,"no paid cross-role method")
    if not through_teachers:
        report = json.loads((folder/"report.json").read_bytes())
        require(report["autonomous"] is True and report["authority"] is False and report["method_protocol"]==8 and
                traces=={k:v["trace"] for k,v in report["episodes"].items()},"changed episode coverage")
        live.submit = lambda q: report["withdrawals"]["all"]
        live.close()
    summary = dict(identity=file_digest(out/"teachers.json"),episodes=episodes,counts=counts,
                   analysis=controls.report(),source=digest(teacher_record["source"]))
    (out/"evidence.json").write_text(encode(summary)+"\n")
    print("proof",summary["identity"],"study",file_digest(out/"evidence.json"),flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("folder","source","prefix","out"):
        p.add_argument(key,type=Path)
    p.add_argument("--through-teachers",action="store_true")
    collect(**vars(p.parse_args()))

"""A single native production ledger and its independently reconstructed public history."""
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from time import perf_counter_ns

from scripts.v21_capture_identity import ROOT
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_methods import MethodReview
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_method_clients import clients
from scripts.v22_operational import require
from scripts.v22_revision_study import public_fields,verify_tickets
from tests.bench.v21_common_online import classify
from tests.bench.v22_ordered_panel import data,encode
from tddesc_tools.run import julia_command,julia_environment,runtime_paths


@contextmanager
def worker(folder, *, driver="v22_fibre_live.jl"):
    require(driver in ("v22_fibre_live.jl", "v22_fibre_reproof.jl"), "wrong native experiment")
    runtime = runtime_paths(ROOT)
    command = julia_command(ROOT,runtime,"-O0",str(Path(__file__).with_name(driver)))
    (folder/"command.json").write_text(encode(command)+"\n")
    counts = Counter()
    with (folder/"native.log").open("xb") as log, subprocess.Popen(
            command,cwd=ROOT,env=julia_environment(runtime),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
            stderr=log) as proc:
        with proc.stdin as send:
            def submit(q):
                start = perf_counter_ns()
                step = q["op"]
                raw = encode(q).encode()+b"\n"
                send.write(raw)
                send.flush()
                line = proc.stdout.readline()
                require(line,"missing production reply to "+step)
                counts[step+"_ns"] += perf_counter_ns()-start
                counts[step+"_jobs"] += 1
                counts[step+"_sent"] += len(raw)
                counts[step+"_received"] += len(line)
                return json.loads(line)
            yield submit
        require(not proc.stdout.read() and proc.wait()==0,"incomplete native generation")
    (folder/"cost.json").write_text(encode(counts)+"\n")


class Production:
    """No hidden solution state or source program is passed to a request."""
    def __init__(self,submit,teachers=(),*,review=False):
        self.submit,self.teachers = submit,teachers
        self.review = review
        self.live = MethodReview(8)
        self.pending = self.event = self.sequence = None
        self.finite = FiniteAudit()
        self.reads = GeneratedReadAudit(strict_regions=True,strict_projection=True)
        self.proofs = {}
        self.causes = set()
        self.paid = 0

    def start(self,game,key,seq,event,raw):
        self.game,self.key = game,key
        self.prior = data(game,key,raw)
        opening = dict(sequence=seq,event=event,visible=public_fields(raw))
        if self.sequence is None:
            source = self.live.fibre.install(self.teachers,seq) if self.teachers else None
            result = self.submit(dict(op="start-policy" if self.review else "start",teachers=self.teachers,**opening))
            require(result==dict(ready=event,source=source),"different teaching transfer")
        else:
            require(self.pending is None and seq==self.sequence+1,"skipped opening")
            result = self.submit(dict(op="reset",**opening))
            require(result==dict(ready=event),"unverified reset")
        self.reads.reset()
        self.sequence,self.event = seq,event
        return result

    def offer(self,cmd):
        require(self.pending is None and cmd[0] in self.prior["available_actions"],"late or repeated order")
        seq = self.sequence+1
        packet = self.submit(dict(op="issue",sequence=seq,command=cmd))
        ticket = packet["ticket"]
        image = self.prior["frame"][-1]
        req,profile = clients(ticket,self.event,cmd,image,bounded=True)
        require(("step_review_version" in ticket) == self.review, "missing review contract")
        plan = self.live.forecast(seq,self.event,cmd,image,req,profile,review=self.review)
        require(encode(packet["plan"])==encode(plan),f"different prospective order at {seq}")
        self.pending = packet
        return packet

    def pay(self,event,group,raw):
        require(self.pending is not None,"unissued payment")
        ticket,plan = self.pending["ticket"],self.pending["plan"]
        seq,cmd = plan["sequence"],plan["command"]
        result = self.submit(dict(op="pay",event=event,group=group,visible=public_fields(raw)))
        response = data(self.game,self.key,raw)
        entry = dict(event_id=event,before_ref=self.event,sequence=seq,action=ticket["action"])
        boundary = classify(self.prior,entry,response)
        require(boundary==result["boundary"],"changed history boundary")
        verified = result["check"]
        verify_tickets(ticket,verified,entry,self.prior,response,boundary,self.reads,self.finite)
        self.live.verify(seq,self.event,event,group,cmd,self.prior["frame"][-1],response["frame"],
                         boundary=="continuous",plan,result["paid"],ticket,verified)
        paid = result["paid"]["fibre"]
        self.paid += sum(row["actual"] is not None for row in paid["uses"])
        for r in paid["revisions"]:
            self.causes.add(event)
            self.proofs[r["id"]] = self.live.fibre.support[tuple(r["scope"])].copy()
        self.pending = None
        self.sequence,self.event,self.prior = seq,event,response
        return result

    def close(self,*,restore=True):
        require(self.pending is None,"unsettled issue")
        out = self.submit(dict(op="close",restore=restore))
        live = self.live.fibre
        ids = set(live.terms)
        require(out["root"]==(live.root and live.root["id"]) and out["pool"]==len(live.pool)
                and out["retired"]==len(ids) and out["withdrawn"]==self.paid,"different upstream revocation")
        cuts = out["selective"]
        require(len(cuts)==len(self.causes) and {c["event"] for c in cuts}==self.causes,
                "missing counterexample removal")
        for c in cuts:
            affected = {i for i,v in self.proofs.items() if c["event"] in v}
            require(affected and c["dropped"]==sorted(affected) and c["kept"]==sorted(ids-affected),
                    "nonlocal or incomplete affected scope")
        return out

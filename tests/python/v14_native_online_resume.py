"""Interrupt the native Julia solver and resume its live original public game on the same server."""
import argparse
from contextlib import contextmanager
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from time import monotonic, sleep
import tomllib
from urllib.request import urlopen

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/"python/src")]

from scripts.evaluate_public25 import prepare_cases
from scripts.v14_public_prefix import choose_prefix, live_cognitive_progress, tracks_source_semantics
from scripts.v14_public_validation import audit_game, original_play_counts
from tests.bench.check_public25 import source_manifest
from tddesc_tools.isolation import environment_server, host_policy, native_access_evidence, validate_public_access
from tddesc_tools.run import read_task, runtime_paths, write_json


def load(path):
    return json.loads(path.read_bytes())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pidfd_call(name, *args):
    """Use the running Linux kernel even when the locked Python was built for older libc headers."""
    if name=="pidfd_open" and hasattr(os,"pidfd_open"):
        return os.pidfd_open(args[0])
    if name=="pidfd_send_signal" and hasattr(signal,"pidfd_send_signal"):
        return signal.pidfd_send_signal(args[0],args[1])
    libc=ctypes.CDLL("libc.so.6",use_errno=True)
    if hasattr(libc,name):
        result=getattr(libc,name)(*args)
    else:
        require(os.uname().machine in ("x86_64","aarch64"),"Missing native pidfd interface for this architecture")
        number={"pidfd_open":434,"pidfd_send_signal":424}[name]
        result=libc.syscall(ctypes.c_long(number),*args)
    if result<0:
        error=ctypes.get_errno()
        raise OSError(error,os.strerror(error))
    return result


def process_signal(fd,sig):
    return pidfd_call("pidfd_send_signal",fd,int(sig),None,0)


def process_start(pid):
    return int((Path("/proc")/str(pid)/"stat").read_text().rsplit(")",1)[1].split()[19])


@contextmanager
def solver_signal(proc,case,julia,pid):
    start=process_start(pid)
    try:
        fd=pidfd_call("pidfd_open",pid,0)
    except OSError as exc:
        if exc.errno!=errno.ENOSYS:
            raise
        def send(sig):
            require(solver_pid(proc,case,julia)==pid and process_start(pid)==start,
                    "The original native solver process changed")
            os.kill(pid,sig)
        yield send
    else:
        try:
            yield lambda sig: process_signal(fd,sig)
        finally:
            os.close(fd)


def stored(public, ref):
    require(re.fullmatch(r"[0-9a-f]{64}",ref),"Invalid content identity")
    raw=(public/"blobs"/ref).read_bytes()
    require(hashlib.sha256(raw).hexdigest()==ref,"Changed public response")
    return json.loads(raw)


def score(public, url, output, *, through=None, closed=False, recorded=False):
    commands=[load(p) for p in sorted((public/"commands").glob("*.json"))]
    opened,=[c for c in commands if c["kind"]=="open_scorecard" and c["completion"]=="confirmed"]
    card=stored(public,opened["response_blob"])["card_id"]
    require(re.fullmatch(r"[A-Za-z0-9_-]+",card),"Invalid public scorecard ID")
    if closed:
        last,=[c for c in commands if c["kind"]=="close_scorecard" and c["completion"]=="confirmed"]
        require(last["http_status"]==200 and json.loads(last["request_body"])["card_id"]==card,
                "Solver closed a different original scorecard")
        stored(public,last["response_blob"])
        body=(public/"blobs"/last["response_blob"]).read_bytes()
    elif recorded:
        body=output.read_bytes()
    else:
        with urlopen(url+"/api/scorecard/"+card,timeout=10) as response:
            require(response.status==200,"Original scorecard is no longer available")
            body=response.read()
    if not recorded:
        output.write_bytes(body)
    data=json.loads(body)
    rows=[(event,stored(public,event["response_blob"])) for event in
          sorted((load(p) for p in (public/"events").glob("*.json")),key=lambda e:e["sequence"])]
    if through:
        end=next(i for i,(e,_) in enumerate(rows) if e["event_id"]==through)
        rows=rows[:end+1]
    expected=original_play_counts(rows)
    received=[dict(game=env["id"],guid=r["guid"],actions=r["actions"],resets=r.get("resets",0),
                   state=r["state"],level=r["levels_completed"]) for env in data["environments"] for r in env["runs"]]
    require(data["card_id"]==card and expected==received,"Server and client disagree about actual moves")
    return {"card":card,"plays":received,"response":hashlib.sha256(body).hexdigest(),"events":len(rows),
            "source":"original_http_close_response" if closed else "independent_http_get"}


@contextmanager
def supervisor(case,service_pid,*,resume=False):
    public=case/"public"
    # Invoke the production entry point from this checkout even when a second
    # checkout is installed editable in the host interpreter.
    code="import sys;sys.path.insert(0,sys.argv.pop(1));from tddesc_tools.public_run import main;raise SystemExit(main())"
    cmd=[sys.executable,"-I","-c",code,str(ROOT/"python/src"),"--config",str(public/"agent.toml"),
         "--public-dir",str(public),"--service-pid",str(service_pid)]
    if resume:
        cmd.append("--resume-online")
    with (case/"grade"/("resume.log" if resume else "fresh.log")).open("xb") as log:
        proc=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=60)


def solver_pid(proc,case,julia):
    public=case/"public"
    state=load(public/"supervision.json")
    require(state["supervisor_pid"]==proc.pid and state["execution_mode"]=="native_host","Unrelated supervisor")
    todo=[state["launcher_pid"]]
    while todo:
        pid=todo.pop()
        root=Path("/proc")/str(pid)
        if not root.exists():
            continue
        argv=(root/"cmdline").read_bytes().split(b"\0")
        if (root/"exe").resolve()==julia.resolve() and os.fsencode(public) in argv and b"--supervised" in argv:
            return pid
        children=root/"task"/str(pid)/"children"
        if children.exists():
            todo.extend(map(int,children.read_text().split()))
    raise RuntimeError("The live launcher has no Julia solver for this public directory")


def interrupt_after_receipt(case,proc,julia,ordinary,deadline,phase):
    public=case/"public"
    last=None
    head=public/"learning/cognitive-current.json"
    delayed=phase=="isolated_fit"
    internal=delayed or phase in ("source_semantics","event_fit")

    def matches(manifest,event):
        if manifest["event"]!=event:
            return False
        if not delayed:
            return manifest["changes"]["phase"]==phase
        progress=manifest.get("cognitive_progress") or {}
        return (manifest["changes"]["phase"]=="settled" and progress.get("open") and
                all(ref!=event and work.get("isolated_endpoint_fits") and work["status"] in ("T","O")
                    for ref,work in progress["open"].items()))
    while monotonic()<deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Fresh solver ended before the interruption (exit {proc.returncode})")
        events=sorted((public/"events").glob("*.json"))
        if not events or not head.is_file() or (not internal and events[-1]==last):
            sleep(.01)
            continue
        if internal:
            point=stored(public,load(head)["manifest"])
            if not matches(point,events[-1].stem):
                sleep(.002)
                continue
        rows=[load(p) for p in events]
        if sum(e["action"]["id"]!=0 for e in rows)<ordinary:
            last=events[-1]
            continue
        pid=solver_pid(proc,case,julia)
        with solver_signal(proc,case,julia,pid) as send:
            send(signal.SIGSTOP)
            stop_by=monotonic()+5
            while monotonic()<stop_by:
                if re.search(r"^State:\s+[Tt]",(Path("/proc")/str(pid)/"status").read_text(),re.M):
                    break
                sleep(.002)
            else:
                raise TimeoutError("Julia did not stop")
            commands=[load(p) for p in sorted((public/"commands").glob("*.json"))]
            watermark=load(head)["manifest"]
            frozen=stored(public,watermark)
            confirmed=sorted((load(p) for p in (public/"events").glob("*.json")),key=lambda e:e["sequence"])
            completed=[c for c in commands if c["kind"] in ("action","reset") and c["completion"]=="confirmed"]
            if (commands[-1]["completion"]!="confirmed" or len(completed)!=len(confirmed)
                    or (internal and not matches(frozen,confirmed[-1]["event_id"]))
                    or len(confirmed)<2 or frozen["event"] not in {e["event_id"] for e in confirmed[-2:]}):
                send(signal.SIGCONT)
                # A response can become visible just before its command descriptor
                # is confirmed. Recheck this same prefix after letting its writer run.
                sleep(.05)
                continue
            require(all(c["event_id"]==e["event_id"] for c,e in zip(completed,confirmed,strict=True)),
                    "Missing confirmed public event at interruption")
            if phase=="source_semantics" and tracks_source_semantics(public):
                scope=frozen["source_watermarks"]
                count=sum(bool(row["action"]["id"]) for row in confirmed)
                if (scope["confirmed"]!=confirmed[-1]["event_id"] or scope["completed"]!=confirmed[-2]["event_id"]
                        or scope["continuation"]["dispatch"]!=frozen["parent"] or choose_prefix(public,count) is not None):
                    send(signal.SIGCONT)
                    raise ValueError("The unfinished receipt advanced the verified source prefix")
            if internal and frozen.get("cognitive_progress") is not None:
                progress=live_cognitive_progress(public)
                count=sum(bool(row["action"]["id"]) for row in confirmed)
                require(progress["confirmed"]==confirmed[-1]["event_id"] and progress["counts"]["N"]==count
                        and choose_prefix(public,count) is None, "An unfinished cognitive root passed the full prefix")
                if delayed:
                    pending=sorted(progress["open"],key=lambda ref:progress["open"][ref]["sequence"])
                    require(progress["completed"]==progress["open"][pending[0]]["before"],
                            "Later intervention advanced past an earlier unfinished fit")
                else:
                    require(progress["completed"]==confirmed[-2]["event_id"] and progress["counts"]["O"]==1,
                            "Confirmed intervention was omitted or passed before cognition finished")
            if not internal and frozen.get("cognitive_progress") is not None and frozen["event"]!=confirmed[-1]["event_id"]:
                progress=live_cognitive_progress(public)
                require(progress["unregistered_receipt"]==confirmed[-1]["event_id"]
                        and progress["counts"]["O"]>=1,
                        "The confirmed transport tail was excluded from the live denominator")
            before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (public/"commands").glob("*.json")}
            interrupted={"supervisor":proc.pid,"solver":pid,"watermark":confirmed[-1]["event_id"],
                         "cognitive_manifest":watermark,"cognitive_event":frozen["event"],"commands":before,
                         "cognitive_phase":frozen["changes"]["phase"],
                         "solver_start_ticks":process_start(pid),
                         "signal":"SIGKILL"}
            if delayed:
                interrupted["unfinished"]=pending
            write_json(case/"grade/interruption.json",interrupted)
            send(signal.SIGKILL)
            return interrupted
    raise TimeoutError("No safe confirmed public prefix before the wall-clock deadline")


def interrupted_by_deadline(case,proc,deadline,ordinary):
    require(proc.wait(timeout=max(1,deadline-monotonic()))==1,"Required cognition did not stop on its deadline")
    public=case/"public"
    watermark=load(public/"learning/cognitive-current.json")["manifest"]
    manifest=stored(public,watermark)
    progress=live_cognitive_progress(public)
    event=progress["confirmed"]
    require(event in progress["open"],"The process stopped before recording the required timeout")
    work=progress["open"][event]
    report=work["failure"]
    require(manifest["changes"]["phase"]=="cognitive_timeout" and work["status"]=="T"
            and 0<report["limit_seconds"]<=report["elapsed_seconds"]
            and progress["counts"]["N"]==ordinary and progress["counts"]["T"]>=1
            and progress["counts"]["O"]==0 and choose_prefix(public,ordinary) is None,
            "Measured deadline did not retain the original unfinished fit")
    cut={"supervisor":proc.pid,"watermark":event,"cognitive_event":manifest["event"],
         "cognitive_manifest":watermark,"cognitive_phase":"cognitive_timeout","deadline":report,
         "unfinished":[event,*[r for r in sorted(progress["open"],key=lambda r:progress["open"][r]["sequence"]) if r!=event]],
         "commands":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (public/"commands").glob("*.json")}}
    write_json(case/"grade/interruption.json",cut)


def verify(case,actions):
    public,grade=case/"public",case/"grade"
    cut=load(grade/"interruption.json")
    service=load(public/"native-access.json")["service"]
    before=score(public,service["url"],grade/"scorecard-at-interruption.json",through=cut["watermark"],recorded=True)
    # The official SDK deletes the live card on CLOSE. Its HTTP response is the final public scorecard.
    after=score(public,service["url"],grade/"scorecard-at-end.json",closed=True)
    require(before["card"]==after["card"] and before["plays"][0]["guid"]==after["plays"][0]["guid"],
            "Resumption changed the original scorecard or play")
    require(all(hashlib.sha256((public/"commands"/n).read_bytes()).hexdigest()==h for n,h in cut["commands"].items()),
            "A command preceding the interruption changed")
    audit=audit_game(public,case.name)
    if cut.get("cognitive_phase")=="cognitive_timeout" and actions==before["plays"][0]["actions"]:
        recovery=load(public/"learning/cognitive-recovery.json")
        counts=audit["cognitive_closure"]["counts"]
        supervision=load(public/"supervision.json")
        commands=[load(p) for p in sorted((public/"commands").glob("*.json"))]
        posts=re.findall(r'"POST ([^ ]+) HTTP/[0-9.]+" 200 ',(grade/"environment.log").read_text())
        require(recovery["watermark"]==cut["watermark"]
                and recovery["continued_interventions"]==cut.get("unfinished",[cut["watermark"]])
                and not recovery["reprocessed"] and counts["T"]==counts["O"]==0 and counts["N"]==actions
                and audit["ordinary_actions"]==actions and posts==[c["path"] for c in commands]
                and supervision["launch_mode"]=="online_resume" and supervision["code"]==0,
                "Timeout recovery did not close the original event without another action")
        result={"game":case.name,"execution_mode":"native_host","interruption":cut,"before":before,"after":after,
                "verified_resume":recovery,"cognitive_counts":counts,"server_posts":posts,"ordinary_actions":actions}
        write_json(grade/"audit.json",audit)
        write_json(case.parent/"verification.json",result)
        print(json.dumps(result,ensure_ascii=False),flush=True)
        return
    restored,=audit["resumed_ledgers"]
    require(restored["watermark"]==cut["watermark"] and restored["original_manifest"]==cut["cognitive_manifest"],
            "The new solver did not recover the interrupted source")
    if cut.get("cognitive_phase") in ("source_semantics","event_fit","cognitive_timeout"):
        require(restored["continued_interventions"]==[cut["watermark"]] and not restored["reprocessed"],
                "The original ingested event did not continue without reprocessing")
        require(audit["source_semantics"]["events"]==len(audit["event_ids"]),
                "A confirmed event did not finish its source semantics")
    if cut.get("unfinished") and cut["cognitive_phase"]=="settled":
        require(restored["continued_interventions"]==cut["unfinished"] and not restored["reprocessed"],
                "Recovery lost an isolated older fit or reprocessed a confirmed action")
    supervisor=load(public/"supervision.json")
    native=load(case/"private/online-resumes"/(restored["resume_id"]+".json"))
    require(native["interrupted"]["supervisor_pid"]==cut["supervisor"]!=native["supervisor"]
            and native["supervisor"]==supervisor["supervisor_pid"] and supervisor["launch_mode"]=="online_resume"
            and supervisor["code"]==0 and supervisor["state"]=="FINISHED","The original supervisor was not replaced by a successful online resume")
    require(audit["ordinary_actions"]==actions and restored["next_confirmed"] in audit["event_ids"],
            "The real successor failed to execute the remaining budget")
    if tracks_source_semantics(public):
        selected=choose_prefix(public,actions)
        require(selected and selected[-1]["event_id"]==audit["event_ids"][-1],
                "The completed source prefix did not include the confirmed successor")
    commands=[load(p) for p in sorted((public/"commands").glob("*.json"))]
    server_log=(grade/"environment.log").read_text()
    posts=re.findall(r'"POST ([^ ]+) HTTP/[0-9.]+" 200 ',server_log)
    require(posts==[c["path"] for c in commands] and all(c["completion"]=="confirmed" for c in commands),
            "Server POSTs do not agree one-to-one with the immutable client commands")
    route="/api/scorecard/"+before["card"]
    require(len(re.findall(r'"GET '+re.escape(route)+r' HTTP/[0-9.]+" 200 ',server_log))>=2,
            "The independent observer and resumed solver did not both read the open original card")
    write_json(grade/"audit.json",audit)
    result={"game":case.name,"execution_mode":"native_host","uid":service["uid"],"server_pid":service["pid"],
            "interruption":cut,"before":before,"after":after,"verified_resume":restored,"server_posts":posts,
            "ordinary_actions":audit["ordinary_actions"],"terminal_state":audit["state"]}
    write_json(case.parent/"verification.json",result)
    print(json.dumps(result,ensure_ascii=False),flush=True)


def run(args):
    output=args.output.resolve()
    if args.audit_existing:
        verify(output/args.game,args.actions)
        return
    output.mkdir(parents=True,exist_ok=False)
    runtime=runtime_paths(ROOT)
    require(host_policy(runtime)["mode"]=="current_user","This diagnostic uses the current native host user")
    suite=read_task(ROOT/"config/acceptance/arc_public25.toml")
    last=args.actions if args.phase=="cognitive_timeout" else args.actions-1
    require(args.game in suite["game_ids"] and 1<=args.interrupt_after<=last,"Invalid bounded original-game test")
    bundle=args.bundle.resolve()
    games=bundle/"environment_files"
    pin=source_manifest(bundle/"offline_public_games_manifest.json",games,suite["game_ids"])
    prepare_cases(output,[args.game],ROOT/"config/v14_public25.toml",suite,bundle)
    case=output/args.game
    public,grade=case/"public",case/"grade"
    server_log=grade/"environment.log"
    with environment_server(ROOT,runtime,suite["environment_config"],games,case/"private/server",server_log,startup_timeout=90) as (url,pid):
        require(tomllib.loads((case/"agent.toml").read_text())["execution"]["memory_enforcement"]=="native_process",
                "Expected native process memory enforcement")
        profile=(case/"agent.toml").read_text().replace("[execution]",f"[execution]\nmax_ordinary_actions = {args.actions}")
        if args.julia_opt_level is not None:
            profile=profile.replace("[execution]",f"[execution]\njulia_opt_level = {args.julia_opt_level}")
        if args.phase in ("cognitive_timeout","isolated_fit"):
            require(args.cognition_seconds is not None and args.cognition_seconds>0,"Specify the measured cognition deadline")
            profile=profile.replace("[execution]",f"[execution]\nrequired_cognition_seconds = {args.cognition_seconds}")
        profile=re.sub(r"(?m)^base_url\s*=.*$",f"base_url = {json.dumps(url)}",profile)
        (public/"agent.toml").write_text(profile)
        original=pin["games"][args.game]
        write_json(public/"arc-source.json",{"environment":"official_offline_http","game_id":args.game,
            "game_source_sha256":original["source_sha256"],"metadata_sha256":original["metadata_sha256"],
            **{k:pin[k] for k in ("catalog_sha256","toolkit","engine")}})
        access=native_access_evidence(ROOT,runtime,url,public,private_paths=(bundle,case/"private"),service_pid=pid)
        write_json(public/"native-access.json",access)
        validate_public_access(access,root=ROOT,runtime=runtime,public=public)
        deadline=monotonic()+args.timeout
        with supervisor(case,pid) as fresh:
            if args.phase=="cognitive_timeout":
                interrupted_by_deadline(case,fresh,deadline,args.interrupt_after)
            else:
                interrupt_after_receipt(case,fresh,Path(runtime["julia"]["executable"]),args.interrupt_after,deadline,args.phase)
                require(fresh.wait(timeout=60) in (137,-signal.SIGKILL),"Fresh solver did not report the requested interrupt")
        score(public,url,grade/"scorecard-at-interruption.json")
        with supervisor(case,pid,resume=True) as successor:
            exit_code=successor.wait(timeout=max(1,deadline-monotonic()))
            require(exit_code==0,f"Restoring the original public session failed (exit {exit_code})")
        verify(case,args.actions)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--bundle",required=True,type=Path)
    parser.add_argument("--game",default="wa30-ee6fef47")
    parser.add_argument("--actions",type=int,default=6)
    parser.add_argument("--interrupt-after",type=int,default=2)
    parser.add_argument("--phase",choices=("confirmed_tail","source_semantics","event_fit","cognitive_timeout","isolated_fit"),default="confirmed_tail")
    parser.add_argument("--cognition-seconds",type=float)
    parser.add_argument("--julia-opt-level",type=int,choices=range(4))
    parser.add_argument("--audit-existing",action="store_true",help="read an actual prior live case without dispatching commands")
    parser.add_argument("--timeout",type=int,default=1800)
    run(parser.parse_args())

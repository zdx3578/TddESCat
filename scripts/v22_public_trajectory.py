"""只读复核闭合 worker 的原始动作、接收、独立检查及后续计价。

用法见 --help。原 worker 的结论和外部凭原件重算的结论分栏保存。
不会补写原票，也不以独立复读提升原批资格。
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]

from scripts import v22_failed_cases, v22_growth_report, v22_public_costs, v22_value_continuity
from scripts.v14_public_prefix import checked_payment_seal, read_public_file
from scripts.v20_control import checked_action_opportunities, command
from scripts.v21_capture_identity import attempt_ledger
from scripts.v22_authority import AuthorityAudit
from scripts.v22_chain_review import fields, read, write
from scripts.v22_fibre_contract import public_protocol
from scripts.v22_fork_identity import _source_ids
from scripts.v22_forks import timeline
from scripts.v22_health import require
from scripts.v22_live_health import root_for
from scripts.v22_phase_contract import producer_availability, producer_contract, producer_projection, supervision
from scripts.v22_projection import ProjectionLedger
from scripts.v22_receipts import Receipts
from scripts.v22_step_recheck import aggregate, command_reading, frame
from scripts.v22_step_sources import domain, original_dispatches
from tests.bench.v21_common_online import audit


def guard(route, boundary, frames):
    """只检验已服务一腿在本次公开帧内明确声明的保护，不外推期限。"""
    if not route or not route["offer"]:
        return dict(status="no_plan")
    if not route["served"]:
        return dict(status="unserved")
    offer = route["offer"]
    kind = offer["kind"]
    if kind not in ("prepare", "continue"):
        return dict(status="no_plan")
    values = offer["plan"].get("holds" if kind == "prepare" else "protected")
    if values is None:
        return dict(status="unknown", leg=kind)
    if not values:
        return dict(status="empty", leg=kind)
    if boundary != "continuous":
        return dict(status="boundary", leg=kind)
    require(frames, "missing ordered guard frames")
    sites = {}
    for x,y,v in values:
        require(all(type(k) is int for k in (x,y,v)) and (x,y) not in sites and 0 <= v <= 255
                and 0 <= y < len(frames[0]) and 0 <= x < len(frames[0][y]), "invalid protected site")
        sites[x,y] = v
    first = None
    touched = set()
    count = 0
    for i, f in enumerate(frames,1):
        for (x,y),v in sites.items():
            if f[y][x] != v:
                touched.add((x,y))
                count += 1
                if first is None:
                    first = [i,x,y,v,f[y][x]]
    restored = sum(frames[-1][y][x] == sites[x,y] for x,y in touched)
    return dict(status="violated" if first else "held", leg=kind, length=len(frames),
                members=len(sites), damaged=len(touched), damage_occurrences=count, restored=restored, first=first)


def horizon(rows):
    n = len(rows)
    require(len({r["command"] for r in rows}) == len({r["event"] for r in rows}) == n
            and all(i == r["step"] for i,r in enumerate(rows,1)), "broken paid order")
    missing = [r["step"] for r in rows if not r["payment"]]
    require(not missing or missing == [n], "interior missing payment")
    gaps = [r["step"] for r in rows if not r["monitor"]]
    return dict(receipts=n, checks=n-len(missing), monitored=n-len(gaps),
                monitored_prefix=min([n+1,*gaps,*missing])-1, missing_check=missing, missing_monitor=gaps)


def count(rows):
    return dict(checks=sum(bool(r["payment"]) for r in rows), monitored=sum(bool(r["monitor"]) for r in rows),
                guards=Counter(r["guard"]["status"] for r in rows),
                sources=Counter(r["source"] for r in rows),
                restored=sum(r.get("restored",0) for r in rows),
                edits=sum(r.get("transitions",0) for r in rows),
                progress=sum(r["progress"][1] > r["progress"][0] for r in rows),
                physical=aggregate(rows))


def windows(rows):
    return [dict(first=i+1,last=min(i+5,len(rows)),tail=i+5>len(rows),**count(rows[i:i+5]))
            for i in range(0,len(rows),5)]


def physical(step, segment, event, decision, prior, data):
    cmd = list(command(event["action"]))
    require(event["action"] == decision["action"] and event["before_ref"] == decision["before_ref"]
            and event["command_ref"] == decision["command_id"], "wrong paid command")
    status = domain(event,prior,data)
    partition = decision.get("action_opportunities")
    if partition:
        verified = checked_action_opportunities(decision,event,prior)
        require(verified == partition, "unbound ready and offered actions")
    else:
        require(cmd[0] == 7 or decision.get("isolated_probe") is not None, "missing physical menu")
    candidate = (decision.get("task_arbitration") or {}).get("choice")
    if candidate:
        require(command(candidate["action"]) == tuple(cmd), "different winning action")
    ticket = decision.get("adjacent_effect")
    forecast,ordered = {},{}
    if ticket:
        forecast,ordered = ticket["forecast"],ticket["generation"]["ordered"]
        require(ticket["before"] == event["before_ref"] and forecast["command"] == cmd, "changed prediction")
    edits = [v[1:] for v in forecast.get("edits",()) if v[0] == 0]
    before = frame(prior["frame"][-1])
    data_row = command_reading(step,segment,cmd,before,data["frame"],prior["available_actions"],status,edits,
                               forecast.get("expects_empty",False),ordered=ordered.get("windows"),
                               extent=ordered.get("count"),opportunities=partition["actions"] if partition else None)
    route = decision.get("generated_route")
    if route:
        require(route["selected"] == cmd and route["before"] == event["before_ref"], "detached route")
    data_row.update(event=event["event_id"], command=event["command_ref"], before=event["before_ref"],
                    decision=event["dispatch"]["decision_sha256"], request=event["request_sha256"],
                    prediction=event["dispatch"]["prediction_sha256"], response=event["response_blob"],
                    source=candidate["source"] if candidate else "unknown", final=data["state"],
                    progress=[prior["levels_completed"],data["levels_completed"]],
                    guard=guard(route,status,data["frame"]), unanswered_probe=status=="continuous" and not ticket)
    return data_row


def receive(public, game):
    """两条独立读法逐令会合。保留有回执无计价的末步。"""
    _,session = read(public,"learning/session.json")
    history = timeline(public,game)
    order,segment = [],0
    for i,r in enumerate(history,1):
        if not r["action"][0]:
            segment += 1
        else:
            order.append((i,segment,r))
    rows = []
    for item, disclosure in zip(order, original_dispatches(public,game), strict=True):
        index,section,r = item
        event,decision,prior,data = disclosure
        step = len(rows)+1
        row = physical(step,section,event,decision,prior,data)
        require((row["event"],row["command"],row["decision"],step,tuple(row["action"])) ==
                (r["event"],r["command"],r["decision"],r["step"],r["action"]), "detached trajectory")
        ref = row["command"]
        check = public/"checks"/(ref+".json")
        payment = None
        if check.is_file():
            raw = read_public_file(public,check.relative_to(public))[0]
            payment = sha256(raw).hexdigest()
            checked_payment_seal(public,session,decision,event,row["decision"],payment)
            if version := session.get("unified_search_version"):
                record = json.loads(raw,object_pairs_hook=fields).get("unified_search")
                row["search_cost"] = v22_public_costs.search(record,version)
        else:
            require(not (public/"learning/paid-checks"/(ref+".json")).exists(),"missing published check")
        live = root_for(public)/f"step-{step:06d}.json"
        monitor = None
        if live.is_file():
            monitor, sample = read(live.parent,live.name)
            require((sample["game"],sample["step"],sample["event"],sample["action"],sample["response"]) ==
                    (game,step,row["event"],row["action"],row["response"]), "unrelated step monitor")
        row.update(payment=payment,monitor=monitor,through=index,prefix=r["prefix"])
        rows.append(row)
    require({p.stem for p in (public/"checks").glob("*.json")} == {r["command"] for r in rows if r["payment"]},
            "unbound check file")
    return rows,segment


def growth_prefix(ledger, game, public, *, ballots=False):
    """只在已确认且已独立复算的连续前缀上结算。保留逐步输入供重查。"""
    observer = ledger.unified_search
    if not observer or observer.version != 2:
        return dict(status="unavailable", result=None, evidence=None)
    if not ledger.rows:
        return dict(status="no_receipt", result=None, evidence=[])
    fields = ("step","command","event","before","prefix","action","decision","after_prefix","unified_search")
    require(all(all(k in row for k in fields) and row["after_prefix"]
                and isinstance(row["unified_search"],dict) for row in ledger.rows),
            "incomplete search receipt")
    evidence = [{k:row[k] for k in (*fields,"search_experiment") if k in row} for row in ledger.rows]
    result = v22_growth_report.analyze(evidence,game,public,ballots=ballots)
    return dict(status="checked_prefix",result=result,evidence=evidence)


def group_prefixes(records):
    """同一游戏只汇总原批选定的尝试。此前收费和尾步缺票独立列账。"""
    states, coverage, seen = Counter(), Counter(), set()
    reports = []
    for d in records:
        if not d["original"].get("selected"):
            coverage["unselected"] += 1
            continue
        key, h, prefix = d["game"],d["horizon"],d["prefix_growth"]
        require(key not in seen, "multiple selected attempts")
        seen.add(key)
        coverage.update(selected=1,charged=d["original"]["charged_actions"],
                        receipts=h["receipts"],checked=h["checks"])
        states[prefix["status"]] += 1
        result = prefix["result"]
        if result is None:
            require(prefix["status"] == "unavailable" or
                    (prefix["status"] == "no_receipt" and not h["checks"]), "lost search report")
            continue
        require(prefix["status"]=="checked_prefix" and result["game"]==key and
                result["selected"]==len(prefix["evidence"])==h["checks"] and
                result["prefixes"]==[v22_growth_report.step_of(row) for row in prefix["evidence"]],
                "wrong search horizon")
        reports.append(dict(result,valuation=d["valuations"]))
    verified = v22_growth_report.pool(reports) if reports else None
    if verified:
        # 生长报告的计数范围限于已检查前缀，不能拿来替代整局费用。
        for counts in (verified,*verified["games"].values()):
            counts["verified_actions"] = counts.pop("charged")
    return dict(coverage=coverage,states=states,verified=verified,
                scope="selected_verified_prefixes_only",formal_acceptance=False)


def settle(public, build, game, rows):
    """重读已结算的连续前缀，不要求在线监控完整，也不拟造监控。"""
    producer = supervision(public)
    ledger = Receipts(ProjectionLedger(public, True), native=True, authority=AuthorityAudit(public),
                      strict_regions=producer_contract(producer,build), strict_projection=producer_projection(producer),
                      strict_availability=producer_availability(producer))
    public_protocol(public,pin=producer,ledger=ledger)
    if rows:
        end = rows[-1]["through"]
        verified = audit(public,partial=True,event_limit=end,on_receipt=ledger)
        require(verified["version"] >= 56 and verified["game"]==game and end==verified["through"]
                and ledger.authority.ordinary==ledger.step==len(rows), "unverified predecessor")
        for old, paid in zip(rows,ledger.rows,strict=True):
            require(all(old[k]==paid[k] for k in ("event","command","prefix","decision","before","progress"))
                    and old["action"]==list(paid["action"]), "different value occurrence")
    return v22_value_continuity.analyze(ledger.rows,public), growth_prefix(ledger,game,public,ballots=True)


def inspect(public, build, game, issued):
    cards,guids,missing = _source_ids(public,game,issued)
    rows,resets = receive(public,game)
    bounds = horizon(rows)
    require(issued["charged_actions"] >= len(rows) and issued["resets"] >= resets and
            issued["charged_actions"]-len(rows)+issued["resets"]-resets == issued["unconfirmed"],
            "unequal physical accounting")
    values, growth = settle(public,build,game,rows[:bounds["checks"]])
    return dict(game=game, public=str(public), producer=build, original=issued, horizon=bounds, resets=resets,
                unconfirmed_actions=issued["charged_actions"]-len(rows), identity_missing=missing,
                **count(rows), windows=windows(rows), steps=rows, valuations=values, prefix_growth=growth,
                observed_cost=v22_public_costs.review(public,rows),
                peak=max((max(r["progress"]) for r in rows),default=None),
                final=rows[-1]["final"] if rows else None,formal_acceptance=False), cards,guids


def recheck(task):
    """每局独立复核。某一局的证据损坏应有错误记录并使整条命令失败。"""
    root, output, build, case = task
    started = perf_counter_ns()
    game, receipts, identifiers = case["game"], [], []
    try:
        capture = root/"captures"/game
        status = root/"checks"/game
        read(status,"status.json",case["status"])
        selected = next((a["attempt"] for a in case["attempts"] if a["selected"]),None)
        require(attempt_ledger(capture,game,selected)==case["attempts"],"changed dispatch census")
        for issued in case["attempts"]:
            name = issued["attempt"]
            public = capture/game/("" if name=="initial" else name)/"public"
            require(public.resolve(strict=True)==public,"linked public trajectory")
            if issued["charged_actions"] is None or not issued["commands"] or not (public/"events.jsonl").exists():
                require(not issued["charged_actions"] or issued["unconfirmed"] >= issued["charged_actions"],
                        "missing confirmed public trajectory")
                receipts.append(dict(attempt=name,original=issued,status="no_history"))
                continue
            report,cards,guids = inspect(public,build,game,issued)
            identifiers.extend((role,sha256(token.encode()).hexdigest())
                               for role,items in (("card",cards),("guid",guids)) for token in items)
            file = game+"-"+name+".json"
            digest = write(output,file,report)
            receipts.append(dict(attempt=name,status="checked",file=file,sha256=digest))
        read(status,"status.json",case["status"])
        require(attempt_ledger(capture,game,selected)==case["attempts"],"mutated dispatch during review")
        detail = None
    except (ValueError,AssertionError,KeyError,IndexError,OSError,TypeError,RuntimeError) as exc:
        import traceback
        detail = dict(error=type(exc).__name__,message=str(exc),traceback=traceback.format_exc())
    return dict(game=game,original=case["result"],charged=case["charged"],attempts=receipts,
                failure=detail,elapsed_ns=perf_counter_ns()-started),identifiers


def pool(output, outcomes):
    totals, costs, protection, ids = Counter(),Counter(),Counter(),set()
    rows, cases, profiles, timings = [],[],[],[]
    for case,identity in outcomes:
        for key in identity:
            require(key not in ids,"reused game token across attempts")
            ids.add(key)
        cases.append(case)
        totals.update(games=1,faults=int(case["failure"] is not None))
        if case["charged"] is None:
            totals["unknown_charge"] += 1
        else:
            totals["reported_charged"] += case["charged"]
        charged = 0
        for attempt in case["attempts"]:
            if attempt["status"] == "no_history":
                totals["no_history"] += 1
                charged += attempt["original"]["charged_actions"] or 0
                continue
            _,d = read(output,attempt["file"],attempt["sha256"])
            require(d["game"]==case["game"] and d["original"]["attempt"]==attempt["attempt"],
                    "different game or attempt")
            charged += d["original"]["charged_actions"]
            h = d["horizon"]
            require(h == horizon(d["steps"]) and h["checks"]==d["valuations"]["counts"]["actions"]
                    and d["windows"]==windows(d["steps"]), "changed accounting window")
            meter = d["observed_cost"]
            require(len(meter["steps"])==len(d["steps"]) and
                    all(all(t[k]==s[k] for k in ("step","command","event","payment","monitor"))
                        and t["search"]==s.get("search_cost") for t,s in zip(meter["steps"],d["steps"],strict=True)),
                    "different command or search meter")
            timings.append(meter)
            rows.extend(d["steps"])
            profiles.append({k:d[k] for k in ("game","original","horizon","prefix_growth","valuations")})
            costs.update(d["valuations"]["counts"])
            protection.update(d["guards"])
            totals.update(checked_attempts=1,unconfirmed_actions=d["unconfirmed_actions"],
                          unknown_identity=bool(d["identity_missing"]),resets=d["resets"],checks=h["checks"],
                          monitored=h["monitored"],monitored_prefix=h["monitored_prefix"],
                          wins=d["final"]=="WIN",progress=d["progress"],restored=d["restored"],edits=d["edits"])
        if not case["failure"] and case["charged"] is not None:
            require(charged==case["charged"],"paid attempt lost")
    totals.update(receipts=len(rows))
    return dict(cases=cases, prefix_growth=group_prefixes(profiles), counts=totals, value_counts=costs, guards=protection,
                physical=aggregate(rows), observed_cost=v22_public_costs.pool(timings), status="failed" if totals["faults"] else "reviewed")


def review(root, output, build, jobs):
    from concurrent.futures import ProcessPoolExecutor
    from scripts.v21_capture_identity import verifier_identity
    source = verifier_identity()
    require(not source["dirty"] and jobs>=1,"unfrozen reader or invalid jobs")
    root = root.resolve(strict=True)
    output = output.resolve()
    require(not output.exists() and not output.is_relative_to(ROOT) and not output.is_relative_to(root),
            "use a new external result directory")
    started = perf_counter_ns()
    marker = v22_failed_cases.review(root,build,output/"original")
    _,record = read(output/"original","review.json",marker["sha256"])
    tasks = [(root,output,build,c) for c in record["cases"]]
    with ProcessPoolExecutor(max_workers=jobs) as group:
        data = pool(output,group.map(recheck,tasks))
    require(source==verifier_identity(),"reader changed")
    data.update(source=str(root), build=build, verifier=source, scope=record["scope"], jobs=jobs,
                original=marker, elapsed_ns=perf_counter_ns()-started, formal_acceptance=False)
    print(json.dumps(dict(summary=write(output,"trajectory.json",data),
                          counts=data["counts"],values=data["value_counts"], guards=data["guards"])))
    require(data["status"]=="reviewed","trajectory errors, see trajectory.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path,help="已写回 worker 状态的 public50 或 public300 根目录")
    parser.add_argument("output",type=Path,help="独立的新目录")
    parser.add_argument("--build",required=True,help="原生产者完整提交")
    parser.add_argument("--jobs",type=int,default=1)
    args = parser.parse_args()
    review(args.root,args.output,args.build,args.jobs)

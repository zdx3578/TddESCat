"""Reconstruct heterogeneous failure witnesses before freezing a portable branch generator."""
import gzip
from hashlib import sha256
import json

from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import ink, observed_row, project, syntax, table
from scripts.v22_method_clients import clients, measured
from scripts.v22_operational import digest, require
from scripts.v22_revision_bounds import intervals, joint
from tests.bench.v22_branch_search import (
    Work, attach, closure, evaluate, generalize, programs, teach, transport,
)
from tests.bench.v22_ordered_panel import Trial, data
from tests.bench.v22_ordered_reaudit import inventory
from tests.bench.v22_transfer_source_rule import CHOSEN
from tests.bench.v22_unpaid_questions import ARCHIVE, PANEL, compare


# These prefix coordinates are development data. The values, inferred fields
# and learned program are never constants. The last source is only for reproof
# after deleting the second source, never an additional vote or training term.
SOURCE_LIST = (
    ("ar25-e3c63847", 19, 938, 17, "terminal"),
    ("tu93-2b534c15", 22, 3, 19, "aggregate"),
    ("tr87-cd924810", 30, 3, 16, "aggregate"),
)
BLUEPRINT = dict(generation=1, limit=50, ordinary=list(range(1, 6)), first=4,
                 original=ARCHIVE, replay=PANEL, withheld=CHOSEN, teachers=SOURCE_LIST,
                 population="all_ordinary_after_donors_and_previous_trials",
                 input="unanswered_real_cache_obligations_after_disproved_old_reader",
                 width=2, correction_width=3, authority=False, method_protocol=7,
                 phase_region_version=1, phase_projection_version=0)


def agenda(method, game, step, previous, available):
    require(len(set(available)) == len(available) and
            all(type(a) is int and 1 <= a <= 7 for a in available), "unbound menu")
    options = sorted(set(available).intersection(BLUEPRINT["ordinary"])-{previous[0]})
    return min(([a,-1,-1] for a in options), key=lambda cmd: digest((method,game,step,cmd)), default=None)


def cohort(source, panel, method):
    require(file_digest(source/"summary.json") == ARCHIVE and file_digest(panel/"report.json") == PANEL,
            "different development archive")
    games = inventory(source, panel)["games"]
    eligible, exclusions = [], {}
    for game in sorted(games):
        if game in {v[0] for v in SOURCE_LIST}:
            exclusions[game] = "source"
        elif game in CHOSEN:
            exclusions[game] = "previous_cold_trial"
        else:
            with gzip.open(source/(game+".json.gz")) as stream:
                menu = json.load(stream)[0]["response"]["available_actions"]
            if len(set(menu).intersection(BLUEPRINT["ordinary"])) < 2:
                exclusions[game] = "insufficient_menu"
            else:
                eligible.append(game)
    require(len(games) == len(exclusions)+len(eligible) == 25, "unaccounted title")
    return sorted(eligible, key=lambda g: sha256((method+"/"+g).encode()).hexdigest()), exclusions


def normalized(t):
    """Only the old failure and the local visible table. Remove all chosen extensions."""
    f = t["failure"]
    old = f["ports"]
    count = len(t.get("sensors", ()))
    rows = [tuple(r[:-count] if count else r) for r in t["rows"]]
    events, labels = t["events"], t["target"]
    require(len(rows) == len(labels) == len(set(events)) == len(events) == len(set(t["groups"]))
            == len(t["groups"]) == f["row"] and f["event"] == events[-1] and
            f["issued"] % 2 == 0 and f["issued"]+1 == f["settled"] and f["program"] == syntax(old)
            and len(old) == 1 and 0 < old[0] < len(rows[0]), "unproved collision or repeated group")
    previous = table(rows[:-1], labels[:-1], old)
    require(previous and previous.get(project(rows[-1], old)) == f["expected"] != labels[-1] and
            table(rows,labels,old) is None, "paid evidence does not refute the old program")
    return dict(rows=rows,labels=labels,old=old,events=events)


def prepare(task, history):
    if history is None:
        return
    return attach(task["rows"], task["labels"], task["old"], [history[e] for e in task["events"]])


def proposal(b, row, screen, program):
    require(b and len(b.fields) == 2 and sorted(map(abs, program)) == [1,2] and program[-1] > 0,
            "unbound ordinal")
    cost = Work()
    new = evaluate(b,row,program,screen,meter=cost)
    joined = evaluate(b,row,(-1,2),screen)
    direct = Work()
    terms = [(list(p),evaluate(b,row,p,screen,meter=direct)) for p in programs(b,meter=direct)]
    answers = sorted({v for _,v in terms if v is not None})
    require(new is None or new in answers, "inconsistent conditional closure")
    return dict(new=new,joined=joined,old_first=evaluate(b,row,(1,2),screen),
                transports=[transport(b,row,screen,k) for k in (1,2)],
                direct=answers[0] if len(answers)==1 else None, choices=terms,
                work=vars(cost), exhaustive_work=vars(direct), local=closure(b,row),
                full=closure(b,row,screen), anchored=closure(b,row,screen,retain=True))


def attestation(a,b):
    p = generalize([dict(role=x["role"],roots=x["roots"],allowed=set(map(tuple,x["terms"])))
                    for x in (a,b)])
    require(p is not None, "dependent, conflicting or incomplete teacher pair")
    return p


def visibility(image):
    require(len(image)==64 and all(len(r)==64 for r in image), "unknown geometry")
    return bytes(v for r in image for v in r)


def unique_facts(item,paid):
    role, n, event = item["role"], item["member"], item["event"]
    results = [u for u in paid["uses"] if u["purpose"] == role and n in u["members"]]
    require(len(results)==1 and paid["event"] == event == paid["group"], "missing confirmed original")
    return results[0]


def teaching(submit, source, panel, spec):
    """Replay up to a designated unanswered query, including the original failed call."""
    game, stop, n, validated, role = spec
    ledger = Trial(submit,set())
    history, issued, evidence = {}, {}, {}
    trail = []
    with gzip.open(source/(game+".json.gz")) as dataset, gzip.open(panel/(game+".jsonl.gz")) as logs:
        for record in json.load(dataset):
            seq, event, cmd = record["sequence"], record["event"], record["command"]
            require(seq <= stop, "late teacher observation")
            if not cmd[0]:
                ledger.start(seq,event,data(game,"proof",record["response"]))
                continue
            before = ledger.previous
            issue = ledger.issue(seq,cmd)
            require(issue == json.loads(next(logs))["issue"], "substituted teaching issuance")
            plan,ticket = issue["plan"],issue["ticket"]
            image = ledger.prior["frame"][-1]
            screen = visibility(image)
            history[event] = screen
            if seq == stop:
                live = ledger.state.live
                req,profile = clients(ticket,before,cmd,image,bounded=True)
                earlier = evidence[validated]
                confirmed = unique_facts(earlier,earlier["paid"])
                r = live.active[confirmed["id"]]
                require(confirmed["status"]=="supported" and confirmed["expected"]==confirmed["actual"]
                        and r["checked"] and r["purpose"]==role and n in r["members"]
                        and compare(plan,role,n) is None, "no earlier independent repair or already answered")
                original = normalized(r)
                b = prepare(original,history)
                require(b and r["at"] < 2*validated < 2*stop, "missing previously observable distinction")
                f = r["failure"]
                wrong = evidence[f["issued"]//2]
                failed = unique_facts(wrong,wrong["paid"])
                require(failed["expected"]==f["expected"] and failed["status"]=="refuted"
                        and failed["actual"]==b.labels[-1] and wrong["event"]==f["event"]
                        and earlier["event"] not in r["groups"] and earlier["event"] not in r["roots"]
                        and event not in r["roots"]|r["teaching"] and event==record["group"], "unpaid antecedent")
                prior = next(c for c in issued[f["event"]]["calls"] if c["id"]==failed["id"] and n in c["members"])
                require(prior["inputs"]==list(project(b.rows[-1],f["ports"])) and
                        prior["expected"]==failed["expected"], "label substituted for real pre-action error")
                query = observed_row(image,n,cmd,live.previous["command"],dict(r,sensors=()),profile)
                require(len(query)==len(b.rows[0]) and query not in b.rows, "in-sample recovery")
                for i,r0 in enumerate(r["rows"]):
                    require(r0[len(query):]==tuple(b.raw[i][j-1] for j in r.get("sensors",())),
                            "detached empirical input")
                certificates = dict(local=closure(b,query),full=closure(b,query,screen),
                                    anchored=closure(b,query,screen,retain=True))
                roots = sorted(r["roots"] | r["teaching"] | {before,event,earlier["event"],earlier["before"]})
                source = dict(role=role,origins=original,roots=roots,verified=earlier["event"],test=event,
                              verified_at=validated,created=r["at"],old=f,through=stop,probe=query,
                              raw=[f.hex() for f in b.raw],visible=screen.hex())
            closed = ledger.pay(event,record["group"],data(game,"proof",record["response"]))
            require(closed == json.loads(next(logs))["closed"], "changed native teacher payment")
            trail.append([event,issue["plan"]["seal"],digest(closed)])
            issued[event] = plan
            evidence[seq] = dict(role=role,member=n,event=event,before=before,paid=closed["paid"])
            if seq == stop:
                break
    ledger.close()
    require(closed["boundary"]=="continuous" and stop == seq, "unpaid held-out teacher query")
    actual = ink(record["response"]["frame"][-1], n)
    if role == "aggregate":
        interval = intervals(profile["basis"])
        lo,hi = interval([n])
        answers = measured(req,record["response"]["frame"],event,cmd,closed["check"],profile)
        actual = answers[role,query[0],n]
        admitted = {k:compare(plan,role,k) for k in range(1,4)}
        admitted[n] = actual
        require(lo <= actual <= hi and lo!=hi and not joint(interval,{k:v for k,v in admitted.items()
                                                                  if v is not None}), "forced or infeasible answer")
    terms = sorted(teach(b,query,actual,screen))
    require(terms and not certificates["local"]["answers"], "no new repair over the local language")
    proof = dict(source,actual=actual)
    identity = dict(spec=spec,roots=roots,role=role,terms=terms,fields=b.fields,old=prior,failed=failed,
                    repaired=confirmed,source=proof,certificates=certificates,trace=trail)
    return identity

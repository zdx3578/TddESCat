"""Recover the old preparation from its signed scope and construct a distinct
discrimination experiment from a non-commuting output square. The isolated
branch receives no later answer and cannot dispatch a command.
"""
module HandoffDispute
using TddESCat
const T=TddESCat
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const N=T.NativeActionCategory

function observation(row)
    frames=[permutedims(reshape(hex2bytes(frame),64,64)) for frame in row["frames"]]
    T.PublicObservation("anonymous","episode",frames,row["state"],row["levels"],row["win"],
        G.action(Tuple(Int.(row["command"]))),Int.(row["menu"]),row["reset"])
end

function advance!(d,prior,next,event)
    actual=observation(next)
    actual.state=="NOT_FINISHED" && !actual.full_reset && actual.levels_completed==prior.levels_completed ||
        error("Dispute crossed a boundary")
    delta=T.AdjacentEffects.action_frame_diff(event,d.before,T.action_key(actual.action),
        last(prior.frames),actual.frames)
    D.advance!(d,delta)
    actual
end

function question(request)
    N.begin_dispatch!()
    prefix=request["history"]
    d=D.History()
    obs=observation(first(prefix)["observation"])
    D.begin!(d,first(prefix)["event"],last(obs.frames))
    for item in Iterators.drop(prefix,1)
        obs=advance!(d,obs,item["observation"],item["event"])
    end
    commands=G.Command[Tuple(Int.(c)) for c in request["commands"]]
    before=d.before
    domain=Set{String}()
    frame=last(obs.frames)
    forecasts=T.discovery_forecasts(d,obs,before,commands)
    requirements=T.discovery_requirements(d,obs,before)
    predictions=G.tables(forecasts,before,frame,Set(commands),domain)
    demands=G.tables(requirements,before,frame,Set(commands),domain;need=true)
    offered=NamedTuple[]
    G.build_plans!(NamedTuple[],offered,predictions,demands,frame)
    original=only(p for p in offered if p.scope==request["scope"])
    current=advance!(d,obs,request["first"],request["event"])
    original.command==T.action_key(current.action) || error("Unissued preparation")
    all(f->all(q->G.visible(f,q),original.plan.holds),current.frames) &&
        all(q->G.visible(last(current.frames),q),original.plan.wanted) ||
        error("Preparation or guard failed")
    command=original.plan.caller
    G.admissible(command,current) || error("Unavailable consumer")
    # No service is fabricated for the old plan. Start a clean measurement
    # journal over the observed branch, with just the disputed caller.
    rows=T.discovery_forecasts(d,current,d.before,[command])
    book=G.Memory()
    route=G.prepare(book,current,d.before,[command],rows,(),2;observations=d.samples)
    old=original.effect
    e=only(q for q in only(rows).effects if q.members==old.members && q.phase==old.phase)
    binding=G.rebind_effect(old,e)
    binding.status=="rejected" && e.prior==old.prior && old.value in e.rivals &&
        all(j->first(j)==4,binding.failures) || error("Unidentified disagreement")
    trial=only(t for t in route.experiments if t.command==command && t.id==e.id)
    probe=G.proposal("experiment",command,e;trial)
    (;before,original,binding,branch=d.before,probe,reads=route.reads)
end

# Reopen the original purpose on the real paid branch. A different program
# with the same output type may remain viable; this never issues a command.
function reconsideration(request)
    N.begin_dispatch!()
    history=request["history"]
    d=D.History()
    obs=observation(first(history)["observation"])
    D.begin!(d,first(history)["event"],last(obs.frames))
    for item in Iterators.drop(history,1)
        obs=advance!(d,obs,item["observation"],item["event"])
    end
    caller=Tuple(Int.(request["caller"]))
    producer=Tuple(Int.(request["producer"]))
    members=[Tuple(Int.(m)) for m in request["members"]]
    d.samples[end].command==caller && d.samples[end-1].command==producer ||
        error("Dispute changed a measured command")
    all(k->1<=k<=5,obs.available_actions) || error("Incomplete intervention menu")
    commands=G.Command[(k,-1,-1) for k in obs.available_actions]
    domain=Set{String}()
    before=d.before
    frame=last(obs.frames)
    forecasts=T.discovery_forecasts(d,obs,before,commands)
    requirements=T.discovery_requirements(d,obs,before)
    predictions=G.tables(forecasts,before,frame,Set(commands),domain)
    demands=G.tables(requirements,before,frame,Set(commands),domain;need=true)
    offered=NamedTuple[]
    G.build_plans!(NamedTuple[],offered,predictions,demands,frame)
    current=[p for p in offered if p.plan.caller==caller && p.effect.members==members &&
        p.effect.phase==0 && p.effect.prior==request["prior"]]
    (;before,commands,current,reads=sort!(collect(domain)))
end

N.with_backend(N.contract()) do
    method=isempty(ARGS) ? question : ARGS==["reopen"] ? reconsideration : error("Unknown mode")
    for line in eachline(stdin)
        println(T.JSON.json(method(T.parse_json(line))))
        flush(stdout)
    end
end
end

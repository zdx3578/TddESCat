using TddESCat,CodecZlib,JSON,Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
include("v21_service_reference.jl")

function history!(row)
    m=A.Memory(;solve=N.solve)
    k=T.OnlineKnowledge()
    head=nothing
    for (event,receipt) in row["prefix"]
        obs=T.PublicObservation(receipt["game_id"],"public",T.matrix_frame.(receipt["frame"]),
            receipt["state"],receipt["levels_completed"],receipt["win_levels"],event["action"],
            receipt["available_actions"],receipt["full_reset"])
        current=(;event,observation=obs)
        if !isnothing(head) && event["action"]["id"] in 1:6 && event["before_ref"]==head.event["event_id"]
            push!(k.trials,T.PublicTrial(T.motion_example(head,current),current.observation.action,T.observed_effects(head,current)))
        end
        head=current
    end
    T.refresh_adjacent!(m,k,head.event["event_id"])
    proof=T.revisit_projection(m,k,head)
    (;game=row["game"],decision=row["digest"],prefix=length(row["prefix"]),
        trials=length(k.trials),members=length(m.generated.ordered.cases),proof)
end

function fresh_carriers(rows)
    [sort!(unique(t.key for t in tlist)) for tlist in rows]
end
function shared_carriers(rows)
    carriers=IdDict{Any,NamedTuple}()
    [get!(()->T.transition_carrier(tlist),carriers,tlist).ids for tlist in rows]
end
function timed(f,rows)
    f(rows[1:1])
    GC.gc()
    @timed f(rows)
end

function candidates!(row)
    trials=Dict(Tuple(k)=>[(;key=String(key),contrast=false) for key in keys] for (k,keys) in row["domains"])
    rows=[trials[Tuple(t[1])] for t in row["questions"]]
    old=timed(fresh_carriers,rows)
    revised=timed(shared_carriers,rows)
    @test old.value==revised.value
    # Use only real command ids, ordered model definitions and versions.
    # Raw trials have been projected to their sorted unique keys here.
    groups=Dict{NTuple{3,Int},Vector{NamedTuple}}()
    for (k,reading,keys,versions) in row["questions"]
        isnothing(reading) && continue
        models=[(;version=String(s)) for s in versions]
        r=(;obligation=(;models),definitions=String.(keys),reading)
        push!(get!(Vector{NamedTuple},groups,Tuple(k)),r)
    end
    questions=classes=blocks=conflicts=common=indexable=visits=projected=0
    calls=N.CHANNEL[].counts[8]
    bench=@timed for (key,req) in groups
        q=T.endpoint_projections(req,()).answer
        questions+=length(req)
        classes+=q.classes
        blocks+=q.blocks
        common+=q.common
        conflicts+=q.conflicts
        if !all(t->t.reading,req)
            table=T.endpoint_postings(trials[key],:key)
            indexable+=length(trials[key])
            for (i,r) in enumerate(req)
                r.reading && continue
                projected+=length(trials[key])
                q.representative[i]==i || continue
                visits+=sum(v->length(get(table,v,())),unique(r.definitions);init=0)
            end
        end
    end
    (;game=row["game"],decision=row["digest"],size=row["size"],rows=length(rows),
        domains=length(trials),references=sum(length,rows),shared_references=sum(length,values(trials)),
        before_bytes=old.bytes,after_bytes=revised.bytes,before_time=old.time,after_time=revised.time,
        cap_time=bench.time,cap_bytes=bench.bytes,cap_dispatch=N.CHANNEL[].counts[8]-calls,
        questions,classes,blocks,conflicts,common,indexable,projected,visits)
end

function service_offer(p)
    result=(;source=Symbol(p["source"]),action=p["action"],unit=Symbol(p["unit"]),
        reason=p["reason"],question=p["question"],control=p["control"],
        separation=p["separation"],information=p["information"])
    for (name,key) in ((:goal_continuation,"goal_continuation"),(:receipt_goal,"receipt_goal"))
        if haskey(p,key)
            result=merge(result,NamedTuple{(name,)}((true,)))
        end
    end
    if haskey(p,"planning_service")
        ticket=(; (Symbol(k)=>v for (k,v) in p["planning_service"])...)
        result=merge(result,(planning_service=ticket,))
    end
    if haskey(p,"visual_continuation")
        next=(;prepares=p["visual_continuation"]["next"]["prepares"])
        result=merge(result,(visual_continuation=(;next),))
    end
    if haskey(p,"root_consequence")
        root=p["root_consequence"]
        domain=(;before_ref=root["domain"]["before_ref"],goal_ref=root["domain"]["goal_ref"])
        result=merge(result,(subject=p["subject"],root_consequence=(;domain,action=Tuple(root["action"]),
            guaranteed=root["guaranteed"])))
    end
    result
end

function measured_service(row)
    offers=NamedTuple[service_offer(p) for p in row["offers"]]
    ready=Set(row["ready"])
    groups=T.command_groups(offers)
    leaders=[p for p in offers if p.question in ready]
    settings=(;history=Set(row["history"]),branches=Set(row["branches"]),
        remaining=row["remaining"],before_ref=row["before_ref"],joint_service=row["joint"])
    duties=String.(row["expected"]["duties"])
    labels=Dict{String,Vector{String}}()
    for duty in duties
        kind,_,q=split(duty,':';limit=3)
        labels[duty]=kind=="4" ? [p.question for p in leaders if hasproperty(p,:root_consequence) &&
            p.control && p.root_consequence.domain.goal_ref==q &&
            !isnothing(p.root_consequence.guaranteed) && p.root_consequence.guaranteed<settings.remaining] : [q]
    end
    exclusive=union(Set(p.question for p in leaders if hasproperty(p,:receipt_goal)),settings.history)
    questions=Set(Iterators.flatten(values(labels)))
    relevant=Set(T.action_key(p.action) for p in leaders if p.question in questions)
    active=count(p->T.action_key(p.action) in relevant,leaders)
    classes=Ref(active)
    function native(k,v,s)
        q=N.projection(k,v,s)
        classes[]=q.classes
        q
    end
    inputs=merge(settings,(service_projection=native,))
    old()=explicit_incidence(offers,groups,ready,inputs,labels,duties)
    revised()=T.service_obligations(offers,groups,ready,inputs,labels,duties,exclusive)
    actual=T.continuation_opportunities(offers,groups,ready,inputs)
    T.parse_json(JSON.json(actual))==row["expected"] || error("Changed continuation or witness")
    old()
    revised()
    N.begin_dispatch!() # Exclude compilation, include the first GAP call on this prefix.
    GC.gc()
    w=N.CHANNEL[]
    before=w.counts[8]
    baseline=@timed old()
    cost=@timed revised()
    @test baseline.value==cost.value
    (;game=row["game"],decision=row["digest"],offers=length(offers),leaders=length(leaders),
        groups=length(groups),active,classes=classes[],eligible=length(actual.eligible),
        cap_calls=w.counts[8]-before,seconds=cost.time,bytes=cost.bytes,
        before_time=baseline.time,before_bytes=baseline.bytes)
end

function run(input,dir)
    mkpath(dir)
    N.with_backend(N.contract()) do
        open(input) do file
            stream=GzipDecompressorStream(file)
            for line in eachline(stream)
                row=T.parse_json(line)
                N.begin_dispatch!()
                x=haskey(row,"prefix") ? history!(row) :
                    haskey(row,"offers") ? measured_service(row) : candidates!(row)
                T.atomic_json(joinpath(dir,row["game"]*"-"*string(row["number"])*".json"),x)
                println(x.game," ",row["number"]," ",x.decision)
                flush(stdout)
            end
        end
    end
end
run(ARGS...)

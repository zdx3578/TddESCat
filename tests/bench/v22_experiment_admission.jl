# 逐前缀重建完整菜单的提案。先冻结提案，再读取旧票的服务条件。
# 不进入发令、记账或授权路径。所有旧前缀独立使用空的实验反馈表。
using JSON, TddESCat
const T=TddESCat
const A=T.AdjacentEffects
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const X=T.ExperimentSearch
const N=T.NativeActionCategory
raster(text)=permutedims(reshape(hex2bytes(text),64,64))

function decode(o)
    isnothing(o) && return nothing
    if o["kind"] in ("prepare","continue")
        plan=(; (Symbol(k)=>[Tuple(Int.(p)) for p in rows] for (k,rows) in o["plan"])...)
        return (;kind=o["kind"],command=Tuple(Int.(o["command"])),plan)
    end
    o["kind"]=="experiment" || return (kind=o["kind"],)
    (;kind=o["kind"],command=Tuple(Int.(o["command"])),
        effect=(phase=o["phase"],members=Tuple.(o["members"])),trial=(answers=Int.(o["answers"]),))
end

function offer(p)
    z=(;question=p["question"],source=Symbol(p["source"]),reason=p["reason"],control=p["control"],
        subject=((revision_review=get(p,"review",false),),))
    haskey(p,"guaranteed") && (z=merge(z,(root_consequence=(guaranteed=p["guaranteed"],),)))
    haskey(p,"operational") && (z=merge(z,(operational_probe=(priority=(p["operational"],),),)))
    haskey(p,"generated") && (z=merge(z,(generated_probe=(fresh=p["generated"],),)))
    haskey(p,"phase") && (z=merge(z,(spatial_service=(origin=(motion_experiment=(phase=Symbol(p["phase"]),),),),)))
    p["endpoint"] && (z=merge(z,(endpoint_repetition=true,)))
    p["common"] && (z=merge(z,(common_probe=true,)))
    z
end

# 已由旧回执证明开启了新一轮。固定所有原生产者及已公开的续接集合，
# 仅重新计算这个新问题加入前后的原生准入集合。
function service(a,search)
    batch=NamedTuple[offer(p) for p in a["candidates"]]
    refs(k)=Set(String.(get(a,k,String[])))
    history=refs("history_continuations")
    visual=refs("visual_continuations")
    branches=refs("branch_continuations")
    starts=refs("history_starts")
    function ready(opts)
        T.native_round(N.CHANNEL[],opts,T.ServiceRound(),Set{String}(),
            get(a,"action_comparison_version",0)==3,a["remaining_actions"],nothing,nothing,
            history,visual,branches,p->p.question in starts)
    end
    old=ready(batch)
    old.fresh || error("Not a fresh domain")
    new=if !isnothing(search)
        q=search.search_probe.question
        any(p->p.question==q,batch) && error("Duplicated probe")
        push!(batch,(;question=q,source=:effect_discrimination,reason=search.reason,
                     control=false,subject=[search.definition],search_probe=search.search_probe))
        added=ready(batch)
        added.fresh && q in added.round_ready && setdiff(added.round_ready,[q])==old.round_ready &&
            added.committed_control==old.committed_control && added.history_starts==old.history_starts &&
            added.branch_continuations==old.branch_continuations || error("Changed round protection")
        added
    end
    (;old=sort!(collect(old.round_ready)),new=isnothing(new) ? nothing : sort!(collect(new.round_ready)),
        committed=old.committed_control)
end

function replay(frames,out)
    k=T.OnlineKnowledge()
    d=D.History()
    groups=Dict{String,Union{String,Nothing}}()
    i=0
    while !eof(frames)
        i+=1
        input=JSON.parse(readline(frames))
        before=input["before"]
        prior=raster(input["prior"])
        if input["anchor"]==before
            k=T.OnlineKnowledge()
            d=D.begin!(D.History(),before,prior)
            empty!(groups)
        end
        d.anchor==input["anchor"] && d.before==before && d.frame==prior || error("Broken command continuity")
        menu=collect(Int,input["menu"])
        previous=isempty(d.samples) ? Dict{String,Int}() : G.action(last(d.samples).command)
        obs=T.PublicObservation("opaque","segment",[prior],"NOT_FINISHED",0,1,previous,menu,false)
        commands=G.Command[Tuple(Int.(c)) for c in input["commands"]]
        route=(;before,offer=decode(input["offer"]))
        forecasts=D.forecasts(d,obs,before,commands)
        book=G.Memory()
        G.align!(book,d.anchor)
        plan=X.prepare(k,d,book,obs,commands,forecasts,route,input["remaining"],groups,T.SEARCH_BUILD[])
        probe=isempty(plan.offers) ? nothing : only(plan.offers)
        conditions=JSON.parse(readline(frames))
        conditions["before"]==before || error("Shifted ballot")
        ballot=isnothing(conditions["round"]) ? nothing : service(conditions["round"],probe)
        println(out,JSON.json((;i,before,plan.status,plan.choice,plan.counts,plan.reads,ballot,
            plan.frontier.discrimination,
            q=isnothing(probe) ? nothing : probe.search_probe.question)))
        flush(out)
        after=JSON.parse(readline(frames))
        after["before"]==before || error("Shifted receipt")
        delta=A.action_frame_diff(after["event"],before,Tuple(Int.(after["command"])),prior,raster.(after["windows"]);menu)
        D.advance!(d,delta)
        groups[after["event"]]=after["group"]
    end
    println("count=",i)
end

ispath(ARGS[2]) && error("Existing experiment output")
N.with_backend(N.contract()) do
    T.active_search_inventory()
    Base.ScopedValues.with(T.SEARCH_MODE=>:full,T.SEARCH_BUILD=>ARGS[3]) do
        open(ARGS[1]) do frames
            open(ARGS[2],"w") do out
                @time replay(frames,out)
            end
        end
    end
end

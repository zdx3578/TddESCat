using TddESCat
const T=TddESCat
mutable struct Pages <: AbstractVector{Any}
    graph::Any
    store::T.RunStore
    data::Dict{Int,Any}
end
Base.size(p::Pages)=(p.graph["nodes"],)
function Base.getindex(p::Pages,i::Int)
    page,k=divrem(i-1,p.graph["page_size"])
    return get!(p.data,page+1) do
        T.parse_json(String(T.read_cognitive_owner(p.store,p.graph["pages"][page+1])))
    end[k+1]
end
function frozen_forecasts(store,row)
    g=T.parse_json(String(T.read_blob(store,row["manifest"])))["graph"]
    pages=Pages(g,store,Dict())
    types=T.parse_json(String(T.read_blob(store,g["types"])))
    return T.unpack_cognition(Dict("schema_version"=>1,"types"=>types,"nodes"=>pages,"root"=>row["forecasts"]);store)
end
function compare(store,row)
    fs=frozen_forecasts(store,row)
    step=row["step"]
    cmd=T.read_json(joinpath(store.public_dir,"commands",T.command_id(step+1)*".json"))
    prior=T.checked_receipt(store,cmd)
    frame=last(prior.frames)
    groups=T.public_components(frame)
    current=T.read_json(joinpath(store.public_dir,"commands",T.command_id(step+2)*".json"))
    action=T.checked_receipt(store,current).action
    claims=[q for g in fs for q in g.claims]
    raw=T.query_disagreement(claims,q->q.definition,String)
    refs=unique(String[r for q in claims for r in q.reads])
    plan=String[]
    mix=T.append_forecast_reads!(plan,claims)
    @assert refs==plan
    println(T.JSON.json((;step,queries=mix.queries,raw,events=length(plan),expanded=sum(length(q.reads) for q in claims))))
    function replay(version)
        work=T.ScalarWork(cmd["event_id"],version)
        n=terms=0
        for g in fs
            for (port,part) in pairs(g.choice.fragments)
                (isnothing(part) || !hasproperty(part,:numeric_state)) && continue
                model=g.choice.model.effects[port]
                f=model.numeric
                n+=1
                meters=part.live_meters
                state=T.bound_numeric_state(part.basis,part.family,frame,groups,part.operand.members,action;
                    language=f.role_language,meters,history=[prior.action["id"]],work)
                @assert state==part.numeric_state
                scalar_binding=(;work,version=string(g.choice.model.id),port,channel=T.scope_key(part),
                    action=T.action_key(action),part.operand.capacity)
                instance=part.family==:count && part.visibility!=model.visibility ? nothing : part.instance
                rebuilt=T.numeric_images(f,state,part.basis;upper=part.operand.capacity,scalar_binding,instance)
                @assert rebuilt==part.images
                terms+=length(rebuilt)
            end
        end
        s=T.scalar_work_snapshot(work)
        return (;n,terms,s)
    end
    for version in (1,2,1,2,2,1)
        t=@timed replay(version)
        (;n,terms,s)=t.value
        if version==2 && isempty(s.competition)
            temp=T.ScalarWork("frozen",2)
            @assert T.ranking_disagreement(fs;work=temp,action)==raw
            append!(s.competition,temp.competition)
        end
        data=(;step,n,terms,version,t.time,t.bytes,s.requests,s.bypassed,s.evaluations,
              physical=get(s,:physical,nothing),projection=get(s,:projection,nothing))
        println(T.JSON.json(data));flush(stdout)
        write(joinpath(ARGS[3],"replay-$step-$version.json"),T.JSON.json(s))
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    for line in eachline(ARGS[2])
        compare(T.RunStore(ARGS[1]),T.parse_json(line))
    end
end

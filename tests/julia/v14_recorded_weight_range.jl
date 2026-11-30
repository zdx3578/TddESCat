# Distinguish unrepresentable positive likelihoods from scope-local structural exclusions
# using the original action/response archive and a model frozen from its first real interventions.
include("v14_recorded_click_programs.jl")

function recorded_weight_range(case,output,limit)
    header=T.read_json(joinpath(case,"readback.json"))
    public=header["source"]
    _,entries=confirmed_prefix(public,limit,T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    frozen=[T.read_json(path)["circuit_prediction"] for path in sort(readdir(joinpath(case,"decisions");join=true))]
    scope=first(frozen)["scope"]
    @assert all(p->p["scope"]==scope,frozen)
    record=T.circuit_blob(T.RunStore(case),first(frozen)["model_ref"])
    job=record["job"]
    @assert getindex.(job["schema"],"kind")==["action","response"]
    sources=Set(job["construction_events"])
    last_construction=findlast(e->e.event["event_id"] in sources,entries)
    @assert length(sources)==count(e->e.event["event_id"] in sources,entries)
    tables=Dict(p["action"]["id"]=>Dict(m["id"]=>m["forecast"] for m in p["members"]
        if m["forecast"]["status"]=="supported") for p in frozen)
    priors=Dict(s["identity"]=>log(s["prior"]) for s in job["structures"])
    paths=copy(priors)
    active=Dict{Tuple{String,Int},Dict{String,Float64}}()
    events=String[]
    for i in last_construction+1:length(entries)
        previous,current=entries[i-1].observation,entries[i].observation
        action=current.action["id"]
        previous.levels_completed==job["level"] && haskey(tables,action) || continue
        @assert action in previous.available_actions
        outcome=T.response_class((;state=current.state,advanced=current.levels_completed>previous.levels_completed,
            unchanged=T.same_intervention_context(previous,current) && all(==(last(previous.frames)),current.frames)))+1
        push!(events,entries[i].event["event_id"])
        local_weights=get!(() -> copy(priors),active,(T.relation_context(previous),action))
        for (id,forecast) in tables[action]
            if forecast["structural_support"][outcome]
                lp=forecast["log_probabilities"][outcome]
                @assert isfinite(lp) && lp<=0
                haskey(paths,id) && (paths[id]+=lp)
                haskey(local_weights,id) && (local_weights[id]+=lp)
            else
                delete!(paths,id)
                delete!(local_weights,id)
            end
        end
    end
    @assert allunique(events) && !isempty(paths)
    positive=map(sort!(collect(keys(paths)))) do id
        log_likelihood=paths[id]-priors[id]
        value=T.circuit_weight(log_likelihood)
        @assert exp(BigFloat(log_likelihood))>0 && exp(log_likelihood)==0.0
        @assert value.weight_status=="numeric_unknown" && isnothing(value.weight) && value.log_weight==log_likelihood
        return (;id,log_likelihood,value)
    end
    within=map(collect(values(active))) do losses
        weights=map(T.circuit_weight,collect(values(T.normalized_log_weights(losses))))
        count(w->w.weight_status=="numeric_unknown",weights)
    end
    result=(;public,scope,job=record["id"],events=length(events),event_digest=T.response_digest(events),
        first=first(events),last=last(events),conditional_sequence=positive,
        actual_strata=length(active),within_stratum_underflows=sum(within),
        qualification="ordered_recorded_recomputation")
    T.atomic_json(output,result)
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==3 || error("FROZEN_CIRCUIT_DIR NEW_OUTPUT ORDINARY_ACTION_LIMIT")
    recorded_weight_range(abspath(ARGS[1]),abspath(ARGS[2]),parse(Int,ARGS[3]))
end

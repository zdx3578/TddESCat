# Usage: julia --project=julia/TddESCat tests/bench/v21_goal_producers.jl PUBLIC MANIFEST
# A fixed pre-action observation. The later declaration is read only at
# the end, to disqualify comparisons with a different set of goals.
include("v21_program_rankings.jl")

function prepare_goals(h,i)
    (;visual,spatial,relations)=h.state
    (;obs,knowledge)=i
    before=h.entry.event["event_id"]
    learned=T.learned_advancement(visual,obs.action["id"],before)
    T.refresh_visual_facts!(visual,spatial,obs,before)
    contact=T.contact_goal_domain(visual,spatial,obs)
    return T.public_preparations(relations,obs,learned,contact;access=knowledge.access,
        capabilities=get(h.session,"action_comparison_version",0)==3 ? NamedTuple[] : nothing,
        all_levels=get(h.session,"effect_preparation_version",1)>=5)
end

function measure_producers(i,goals,mode,screen)
    (;obs,knowledge,history,coordinates,meters,live)=i
    trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
    run=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        @timed T.goal_producer_batch(knowledge,goals,obs,history,coordinates,meters;state_history=live,mode,screen)
    end
    cost=(;mode,screen,run.time,run.gctime,run.bytes,counters=trace.counters,
        reuse=Dict(k=>T.reuse_summary(v) for (k,v) in trace.reuse))
    return run.value,cost
end

function check_producers(public_dir,digest)
    planning=TOML.parsefile(joinpath(public_dir,"agent.toml"))["planning"]
    planning["autonomous"] && planning["relation_goals"] && !haskey(planning,"goal") ||
        error("Requires ordinary public goals")
    h=frozen_offer(public_dir,digest)
    mktempdir() do dir
        training=pinned_training(public_dir,h,dir)
        T.with_session_learning(h.session,false) do
            i=scoring_inputs(h,training)
            goals=prepare_goals(h,i)
            isempty(goals) && error("No public goal to compare")
            checks=((:observe,false),(:verify,false),(:reuse,false),(:reuse,true))
            costs=NamedTuple[]
            reference=nothing
            for (cycle,order) in enumerate((checks,reverse(checks),checks)), (mode,screen) in order
                rows,cost=measure_producers(i,goals,mode,screen)
                isnothing(reference) && (reference=rows)
                isequal(rows,reference) || error("Goal evidence or alternatives changed")
                push!(costs,(;cycle,cost...))
            end
            event=h.entry.event
            id=T.command_id(event["sequence"]+1)
            record=T.read_json(joinpath(public_dir,"decisions",id*".json"))["goal_producers"]
            record["before_ref"]==event["event_id"] &&
                record["goals"]==T.parse_json(T.JSON.json(T.goal_query_record.(goals))) ||
                error("Recovered goals differ from the dispatched input")
            println(T.JSON.json((;digest,id,before=event["event_id"],goals=getproperty.(goals,:definition),
                alternatives=length.(getproperty.(reference,:needs)),costs)))
        end
    end
end

length(ARGS)==2 || error("Expected PUBLIC and a settled MANIFEST digest")
check_producers(ARGS...)

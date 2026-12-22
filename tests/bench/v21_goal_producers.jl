# Usage: julia --project=julia/TddESCat tests/bench/v21_goal_producers.jl PUBLIC MANIFEST
# A fixed pre-action observation. The later declaration is read only at
# the end, to disqualify comparisons with a different set of goals.
include("v21_program_rankings.jl")

function prepare_goals(h,i,planning)
    (;visual,spatial,relations)=h.state
    (;obs,knowledge)=i
    before=h.entry.event["event_id"]
    learned=T.learned_advancement(visual,obs.action["id"],before)
    T.refresh_visual_facts!(visual,spatial,obs,before)
    contact=T.contact_goal_domain(visual,spatial,obs)
    shared=T.public_preparations(relations,obs,learned,contact;access=knowledge.access,
        capabilities=get(h.session,"action_comparison_version",0)==3 && !haskey(planning,"goal") ? NamedTuple[] : nothing,
        all_levels=get(h.session,"effect_preparation_version",1)>=5)
    goal=h.state.goal
    if haskey(planning,"goal") && isnothing(goal)
        goal=T.bind_observed_goal(last(obs.frames),planning["goal"])
    end
    return isnothing(goal) ? shared : [goal;shared]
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

function exact_projection(i,rows)
    # Hold ordered multiplicities, original unresolved guards, all binding
    # evidence and the consumer's actual starting program order fixed.
    goals=T.goal_query_record.(getproperty.(rows,:goal))
    bindings=[T.goal_binding(r.goal) for r in rows]
    initial=getproperty.(rows,:initial)
    proofs=getproperty.(rows,:needs)
    starts=[p.definition for p in T.programs_for_relations(i.knowledge,[n for ns in proofs for n in ns])]
    return T.parse_json(T.JSON.json((;goals,bindings,initial,proofs,starts)))
end

function measure_cycle(public_dir,digest,planning,mode,screen,reference;proof=false)
    restore=@timed frozen_offer(public_dir,digest)
    h=restore.value
    mktempdir() do dir
        training=pinned_training(public_dir,h,dir)
        T.with_session_learning(h.session,false) do
            prepare=@timed begin
                i=scoring_inputs(h,training)
                goals=prepare_goals(h,i,planning)
                (;i,goals)
            end
            (;i,goals)=prepare.value
            isempty(goals) && error("No public goal to compare")
            event=h.entry.event
            costs=NamedTuple[]
            for attempt in (:restored,:repeat)
                rows,cost=measure_producers(i,goals,mode,screen)
                check=@timed exact_projection(i,rows)
                if !isnothing(reference) && !isequal(check.value,reference)
                    changed=sort!([k for k in keys(reference) if reference[k]!=check.value[k]])
                    error("Goal evidence changed at $(event["event_id"]) with $mode, screen=$screen in $changed")
                end
                reference=check.value
                push!(costs,(;attempt,cost...,verification=(;check.time,check.bytes,check.gctime)))
            end
            # Open the later record only after freezing and measuring the decision inputs.
            id=T.command_id(event["sequence"]+1)
            decision=T.read_json(joinpath(public_dir,"decisions",id*".json"))
            arb=decision["task_arbitration"]
            shared=filter(g->g isa T.PublicPreparation,goals)
            if !isempty(shared)
                record=decision["goal_producers"]
                record["before_ref"]==event["event_id"] &&
                    record["goals"]==T.parse_json(T.JSON.json(T.goal_query_record.(shared))) ||
                    error("Recovered goals differ from the dispatched input")
            end
            if haskey(planning,"goal")
                haskey(decision,"goal_batch") || error("Explicit historical inputs lack a frozen binding")
                T.parse_json(T.JSON.json(T.producer_goal_query.(goals))) ==
                    [v["query"] for v in decision["goal_batch"]["inputs"]] ||
                    error("Explicit binding differs from original input")
            end
            evidence=nothing
            if proof
                audit=T.GoalProducerAudit()
                run=@timed T.goal_producer_batch(i.knowledge,goals,i.obs,i.history,i.coordinates,i.meters;
                    state_history=i.live,audit)
                exact_projection(i,run.value)==reference || error("Recording filter proofs changed program inputs")
                chosen=arb["choice"]
                choice=(;action=chosen["action"],question=chosen["question"],source=chosen["source"])
                batch=T.goal_producer_record(audit,event["event_id"],i.obs,i.history,i.meters,i.coordinates,
                    !isempty(i.knowledge.programs),(;choice))
                evidence=(;batch,run.time,run.bytes,run.gctime)
            end
            report=(;mode,screen,id,before=event["event_id"],costs,
                restore=(;restore.time,restore.bytes,restore.gctime),prepare=(;prepare.time,prepare.bytes,prepare.gctime))
            (;reference,report,evidence)
        end
    end
end

function check_producers(public_dir,digest)
    planning=TOML.parsefile(joinpath(public_dir,"agent.toml"))["planning"]
    planning["autonomous"] && (planning["relation_goals"] || haskey(planning,"goal")) ||
        error("Requires an enabled goal input")
    reference=nothing
    reports=NamedTuple[]
    proof=nothing
    for (mode,screen) in ((:observe,false),(:reuse,true),(:verify,false),(:verify,true),(:reuse,false),(:observe,true))
        # Restore the real journal for each cell. Only the second pass is
        # allowed to read structures warmed by the first pass.
        GC.gc()
        sample=measure_cycle(public_dir,digest,planning,mode,screen,reference;proof=screen && mode==:reuse)
        reference=sample.reference
        isnothing(sample.evidence) || (proof=sample.evidence)
        push!(reports,sample.report)
        println(stderr,"verified ",mode," screen=",screen," at ",sample.report.before)
        flush(stderr)
    end
    row=first(reports)
    println(T.JSON.json((;digest,row.id,row.before,goals=reference["goals"],starts=reference["starts"],
        alternatives=length.(reference["proofs"]),reports,proof)))
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==2 || error("Expected PUBLIC and a settled MANIFEST digest")
    check_producers(ARGS...)
end

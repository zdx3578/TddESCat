# Read-only forward evaluation on already confirmed original public actions.
include("v14_recorded_click_programs.jl")

function replay_residual_queries(public,source_command,heldout,work)
    issorted(heldout) && all(>(source_command),heldout) || error("Use distinct, later original actions")
    allunique(heldout) || error("An intervention may only be held out once")
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    game,entries=confirmed_prefix(public,last(heldout),catalog;through_sequence=last(heldout))
    by_ordinal=Dict(e.event["sequence"]=>i for (i,e) in pairs(entries))
    source=by_ordinal[source_command]
    pre,post=entries[source-1:source]
    observations=Dict{String,T.PublicEffects}()
    T.replay_effects!(observations,[entries[1:source]])
    real=observations[post.event["event_id"]]
    problems=T.sequence_residual_queries(pre,post,real)
    @assert !isempty(problems)
    @assert problems==T.sequence_evidence(pre,post,real)["residual_queries"]
    knowledge=T.OnlineKnowledge()
    questions=[problems;T.transient_residual_queries(pre,post,real)]
    observation=(;residual_questions=questions,confirmation_group=real.event_id)
    registered=T.register_construction_source!(knowledge,observation,pre,post,real,())
    @assert Set(r.origin.source_query for r in registered if r.origin.reason==:unexplained)==Set(p.id for p in questions)
    @assert all(r->r.origin.response==post.event["response_blob"] && r.origin.before==real.before_id &&
        r.origin.action==post.event["action"],registered)
    restored_sources=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge.dependencies))))
    generation=restored_sources.generation
    knowledge.dependencies=restored_sources
    @assert T.register_construction_source!(knowledge,observation,pre,post,real,())==registered
    @assert knowledge.dependencies.generation==generation
    memory=T.TransitionMemory()
    view(e)=T.EndpointView(last(e.observation.frames),T.public_components(last(e.observation.frames)))
    left,right=view(pre),view(post)
    T.observe_transitions!(memory,pre.observation,post.observation,real.event_id,real.before_id,nothing,
        left.groups,right.groups;residuals=problems)
    T.expand_support_transitions!(memory,work)
    @assert !isempty(memory.residual_claims)
    outcomes=NamedTuple[]
    tested=NamedTuple[]
    for ordinal in heldout
        i=by_ordinal[ordinal]
        before,after=entries[i-1:i]
        # Only the recorded command and its predecessor are inputs to freezing.
        action=after.event["action"]
        original=T.read_json(joinpath(public,"commands",after.event["command_ref"]*".json"))
        @assert T.parse_json(original["request_body"])["game_id"]==game
        context=T.relation_context(before.observation)
        left=view(before)
        bound=T.bind_transition_trials((;transitions=memory),nothing,before.observation,action,left.groups;
            context,before_ref=before.event["event_id"])
        isnothing(bound) && continue
        pending=[t for t in bound.transitions if !isempty(get(t,:residual_origins,()))]
        isempty(pending) && continue
        task=T.relation_task_record(bound)
        prepared=T.relation_prediction((;before_ref=before.event["event_id"]),(;action),nothing,task)
        @assert prepared.payload["action"]==action && prepared.before_ref==before.event["event_id"]
        push!(tested,(;ordinal,obs=before.observation,action,context,keys=[t.key for t in pending]))
        count_before=sum(length,values(memory.residual_results);init=0)
        after_view=view(after)
        settled=T.observe_transitions!(memory,before.observation,after.observation,after.event["event_id"],
            before.event["event_id"],bound,left.groups,after_view.groups;context)
        checks=Dict(r.key=>r for r in settled.checks)
        for trial in pending
            check=checks[trial.key]
            @assert prepared.payload["predicted_values"]["endpoint-"*trial.key]==trial.expected
            declared=prepared.payload["predicted_values"]["residual-"*trial.key]
            @assert declared==trial.residual_contracts && issubset(trial.reads,prepared.payload["event_reads"])
            for r in check.residual_checks
                p=memory.residual_problems[r.problem]
                @assert real.event_id!=r.consumer_event && allunique(r.queries)
                pixels=[checkbounds(Bool,after_view.frame,y+1,x+1) ? Int(after_view.frame[y+1,x+1]) : nothing for (x,y) in p.points]
                if r.status!=:unknown
                    expected=all(==(p.new),pixels) ? :supported : :refuted
                    @assert expected==r.status
                end
                scoped=get(memory.residual_results,(r.candidate,r.signature,r.context,r.problem),Dict())
                @assert scoped[r.consumer_event]==r.status
                @assert all(q->q.query_ref in r.queries && q.window==:final,
                    filter(q->q.query_ref in r.queries,trial.query_refs))
                # The exact operation is reproducible using the command-relative public support.
                rule=memory.candidates[r.candidate].rule
                push!(outcomes,(;ordinal,r...,before_blob=before.event["response_blob"],after_blob=after.event["response_blob"],
                    frozen=[q for q in trial.query_refs if q.query_ref in r.queries],reads=trial.reads,
                    prospective=only(c for c in declared if c.problem==r.problem),
                    syntax=T.support_syntax(rule),raw=pixels,unchanged_problem=p==only(filter(x->x.id==r.problem,problems))))
            end
            # Deliberately revisit the same confirmed answer to check idempotence.
            prior=sum(length,values(memory.residual_results);init=0)
            T.settle_residual_ports!(memory,trial,check.queries,before.event["event_id"],after.event["event_id"],context)
            @assert sum(length,values(memory.residual_results);init=0)==prior
        end
        @assert sum(length,values(memory.residual_results);init=0)>=count_before
    end
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
    @assert restored.residual_problems==memory.residual_problems && restored.residual_claims==memory.residual_claims &&
        restored.residual_results==memory.residual_results
    frontier(state)=[(f.event,f.phase,f.diagonal,f.position) for f in state.support_queue]
    @assert frontier(restored)==frontier(memory)
    retained=NamedTuple[]
    for former in tested
        old=T.EndpointView(last(former.obs.frames),T.public_components(last(former.obs.frames)))
        available=T.transition_trials(memory,former.obs,former.action,old,former.context)
        resumed=T.transition_trials(restored,former.obs,former.action,old,former.context)
        @assert Dict(t.key=>(t.version,t.supported_here,get(t,:residual_qualified,())) for t in available)==
            Dict(t.key=>(t.version,t.supported_here,get(t,:residual_qualified,())) for t in resumed)
        for key in former.keys
            row=findfirst(t->t.key==key,available)
            for ((k,signature,context,id),statuses) in memory.residual_results
                (k,context)==(key,former.context) || continue
                if :refuted in values(statuses)
                    @assert isnothing(row) || id ∉ get(available[row],:residual_qualified,())
                    state="withdrawn"
                elseif :supported in values(statuses)
                    @assert !isnothing(row) && id in available[row].residual_qualified
                    if length(memory.residual_problems[id].points)==available[row].expected.total
                        @assert available[row].supported_here
                    end
                    state="retained"
                else
                    continue
                end
                push!(retained,(;ordinal=former.ordinal,key,context,signature,id,state))
            end
        end
    end
    return (;public,game,source_command,source=real.event_id,source_blob=post.event["response_blob"],
        scope="offline_replay_of_recorded_original_commands",work,problems,registered,
        restored=(;problems=length(restored.residual_problems),scoped_ledgers=length(restored.residual_results),frontier=length(restored.support_queue)),
        candidates=length(memory.residual_claims),
        ledger_interventions=length(Set(e for row in values(memory.residual_results) for e in keys(row))),
        proposed=length(outcomes),supported=count(r->r.status==:supported,outcomes),
        refuted=count(r->r.status==:refuted,outcomes),unresolved=count(r->r.status==:unknown,outcomes),eligibility_after=retained,outcomes)
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=4 || error("Usage: PUBLIC SOURCE_COMMAND WORK HELDOUT_COMMAND...")
    println(T.JSON.json(replay_residual_queries(abspath(ARGS[1]),parse(Int,ARGS[2]),parse.(Int,ARGS[4:end]),parse(Int,ARGS[3]))))
end

# Offline, read-only. Reconstruct a mixed count port at its actual dispatch,
# and compare the three physical algorithms on the same frozen inputs.
module CountPlanAudit
using TddESCat
const T=TddESCat

function load_port(store,history,index)
    before,after=history[index-1],history[index]
    event=after.event
    dot=T.read_json(T.store_path(store,"learning","cognitive-journal",event["before_ref"]*"-dispatch.json"))
    page=T.parse_json(String(T.read_blob(store,dot["manifest"])))
    @assert page["event"]==before.event["event_id"]==event["before_ref"] && page["changes"]["phase"]=="dispatch"
    @assert page["response"]==event["dispatch"]["before_response"]
    run=T.unpack_epoch_graph(store,page["graph"])["run"]
    ticket=run.ticket
    T.verify_cognitive_decision(store,ticket;verify_storage=true)
    @assert ticket.decision_sha256==event["dispatch"]["decision_sha256"]
    @assert ticket.item.action==event["action"] && ticket.before==event["before_ref"]
    decision=T.read_public_decision(store,event["command_ref"]*".json")
    action=ticket.item.action
    votes=decision["scalar_work"]["competition"]
    vote=only(filter(v->Tuple(v["action"])==T.action_key(action),votes))
    candidates=[g for g in vote["attempts"] if !isnothing(g["demand"]) && !isnothing(g["demand"]["partition"])]
    group=argmax(g->g["active"],candidates)
    port=only(f for f in ticket.item.forecasts if first(f.claims).definition_version==group["version"])
    knowledge=run.state.knowledge
    model=first(a for a in Iterators.flatten((knowledge.active,values(knowledge.observed_conditions)))
                if a.rule.id==port.choice.model.id && T.active_id(a)==group["version"])
    claim=first(port.claims)
    frame=last(before.observation.frames)
    projection=T.meter_role_projection(frame,T.public_components(frame),only(port.choice.fragments).live_meters)
    T.freeze_role_projection!(projection,[(name,r.template) for (name,r) in only(model.rule.effects).numeric.role_language])
    feedback=knowledge.query_feedback
    # The volatile digest cache is not checkpointed. Before enabling the
    # fresh-port algorithm, test every identity with the direct producer.
    selected=(;port.choice.fragments,reason=port.qualification)
    return (;model,frame,selected,projection,feedback,claim,history=run.state.history,
            state_history=ticket.item.state_history,port,action,components=T.color_components(frame),
            event=event["event_id"],manifest=dot["manifest"])
end

function evaluate(row,mode,reader)
    (;model,frame,selected,projection,feedback,claim,history,state_history,action,components)=row
    memo=T.EffectDefinitionMemo(plan_version=Int(mode===:sparse))
    Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>memo,T.COUNT_BRANCH_DEMAND=>true,
            T.COUNT_PARTITION=>(mode!==:direct),T.COUNT_SINGLETON_SOURCES=>true) do
        activation=T.MeterActivation(projection,Dict(claim.channel=>1);version=3,digests=Set{String}())
        demand=Ref{Any}(nothing)
        retired=NamedTuple[]
        count_bases=NamedTuple[]
        claims=T.frozen_effect_queries(model,selected,frame,history,claim.context,feedback;
              source=claim.before_ref,action,state_history,components,transients=nothing,retired,
              version=claim.definition_version,digest=claim.semantic_digest,project_declarations=true,
              activation,demand,count_bases,guard_work=T.CountGuardWork(),attempted=Ref(0))
        isempty(retired) || error("Protected qualification")
        isnothing(state_history) || T.add_history_reads!(claims,state_history.reads)
        initial=length(claims.slots)
        answer=reader===:definition ? T.discrimination_definitions(((;claims),)) :
               reader===:identity ? T.restore_count_identities!(claims) :
               T.ranking_disagreement(((;claims),))
        return (;claims,count_bases,initial,answer,retired,demand=demand[])
    end
end

function study(public,output,step,first_mode)
    ispath(output) && error("Report exists")
    store=T.RunStore(public)
    history=T.recover_run(store;read_only=true)
    index=findall(x->!iszero(x.event["action"]["id"]),history)[step]
    load=@timed load_port(store,history,index)
    row=load.value
    expected=evaluate(row,:direct,:identity)
    @assert all(q->!haskey(row.feedback,(q.definition,q.qualification)),expected.claims)
    @assert collect(T.projected_receipt_claims(expected.claims,Dict()))==collect(row.port.claims)
    modes=[:direct,:columns,:sparse]
    first_mode in modes || error("Unknown trial order")
    modes=circshift(modes,1-findfirst(==(first_mode),modes))
    costs=NamedTuple[]
    comparisons=NamedTuple[]
    for reader in (:value,:definition,:identity)
        oracle=evaluate(row,:direct,reader)
        deliveries=Dict{Symbol,NamedTuple}()
        for trial in 1:7, mode in (isodd(trial) ? modes : reverse(modes))
            timing=@timed evaluate(row,mode,reader)
            result=timing.value
            pending=T.has_pending_count(result.claims)
            @assert pending==(mode!==:direct && reader!==:identity)
            @assert result.answer==oracle.answer
            @assert result.count_bases==expected.count_bases && collect(result.claims)==collect(expected.claims)
            # Compare the original claims including qualification/withdrawal
            # identities. Replay does not measure external maintenance costs.
            deliveries[mode]=(;input=(row.manifest,row.event,trial),reader,
                answers=reader===:identity ? collect(result.answer) : result.answer,
                claims=collect(result.claims),sources=result.count_bases,withdrawals=result.retired,
                elapsed_ns=round(Int,timing.time*1_000_000_000),maintenance_ns=nothing)
            if length(deliveries)==length(modes)
                for candidate in (:columns,:sparse)
                    comparison=T.compare_count_deliveries(deliveries[:direct],deliveries[candidate])
                    @assert comparison.equivalent
                    push!(comparisons,(;trial,reader,candidate,comparison))
                end
                empty!(deliveries)
            end
            push!(costs,(;trial,reader,mode,result.initial,timing.time,timing.bytes,timing.compile_time,timing.gctime))
        end
    end
    identity=T.read_json(joinpath(dirname(dirname(public)),"identity.json"))
    report=(;capture=identity["git_commit"],step,row.event,row.manifest,julia=string(VERSION),
          script=T.content_hash_file(@__FILE__),count=length(expected.claims),costs,comparisons,
          source=Dict(f=>T.content_hash_file(joinpath(dirname(pathof(T)),f))
              for f in ("CountDemand.jl","CountPlan.jl","DeclarationProjection.jl","MechanismPrediction.jl")),
          load=(;load.time,load.bytes,load.compile_time))
    T.atomic_json(output,report)
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)==4 || error("Expected PUBLIC REPORT STEP FIRST_MODE")
    CountPlanAudit.study(ARGS[1],ARGS[2],parse(Int,ARGS[3]),Symbol(ARGS[4]))
end

# Bound to one invocation. Rules sharing a patch share only the explanation
# of the necessary condition, never the evidence used to establish a goal.
struct GoalProducerAudit
    ranked::IdDict{ActiveMechanism,String}
    inputs::Vector{NamedTuple}
    pending::Vector{Int}
    profiles::Dict{String,NamedTuple}
    rules::Vector{NamedTuple}
    commands::Vector{Tuple{Int,Int,Int}}
    evaluations::Vector{NamedTuple}
    programs::Vector{NamedTuple}
end

GoalProducerAudit()=GoalProducerAudit(IdDict{ActiveMechanism,String}(),NamedTuple[],Int[],Dict(),NamedTuple[],Tuple{Int,Int,Int}[],NamedTuple[],NamedTuple[])

function goal_meter_source(binding)
    isnothing(binding) && return nothing
    face=binding.face
    return (;box=meter_window(face.box),face.source,fill=Int(face.fill),rim=Int(face.rim),
        blank=Int(binding.blank),binding.from_end,binding.calibrated_at)
end

function producer_goal_query(goal)
    query=goal_query_record(goal)
    goal isa ObservedGoal && (query["role_geometry"]=goal.role_geometry)
    return query
end

function register_goal_inputs!(audit,rows)
    isempty(audit.inputs) || error("Goal audit crossed a prefix")
    for (index,row) in enumerate(rows)
        goal=row.goal
        query=producer_goal_query(goal)
        explicit=goal isa ObservedGoal
        all(==(proven),row.initial) || push!(audit.pending,index)
        push!(audit.inputs,(;explicit,query,initial=map(string,row.initial)))
    end
end

function register_goal_rule!(audit,model,code,reason,accepted,exclusions)
    rule=model.rule
    patch=rule.patch
    change=isnothing(patch) ? nothing : (;patch.shape,patch.fixed,patch.moving)
    measurements=[goal_meter_source(e.measurement) for e in rule.effects if e.family==:measurement]
    # Don't materialize a rule by goal table in the decision. Retain one
    # certificate per distinct write profile in this exact frame.
    inputs=(;change,model.condition.complete,measurements,writers=String.(getproperty.(rule.effects,:family)))
    profile=semantic_hash(inputs)
    if !haskey(audit.profiles,profile)
        audit.profiles[profile]=(;inputs,reason,accepted=audit.pending[accepted],exclusions)
    end
    version=get(()->active_id(model),audit.ranked,model)
    push!(audit.rules,(;code,rule=rule.id,version,profile,source=rule.training_event,
        counterexamples=copy(model.counterexamples)))
end

function record_goal_attempt!(audit,index,command,attempt,bindings,table)
    (;base,gate,body)=attempt
    contract=isempty(bindings) ? nothing : body.contract
    push!(audit.evaluations,(;index,command,base=string(base),gate=isnothing(gate) ? nothing : string(gate),
        projected=!isnothing(body) && !isnothing(body.frame),typed=!isnothing(body) && !isempty(body.contract.rows),
        requests=table.work.requests,executions=table.work.requests-table.work.reused,bindings,contract))
end

function register_goal_program!(audit,target,cursor,result,start)
    use=isnothing(result) ? nothing : result.regression.producer
    producer=isnothing(use) ? nothing : (;use.rule,use.action,use.establishes)
    subject=isnothing(start) ? nothing : (start.note["service_question"],(start.forecast.contract,start.forecast.target))
    push!(audit.programs,(;target,definition=cursor.program.definition,step=cursor.next_step,
        established=!isnothing(result),producer,subject,action=isnothing(start) ? nothing : start.item.action))
end

function goal_program_votes(p,arbitration)
    isnothing(p.action) && return NamedTuple[]
    ranked=arbitration.compatible_service_votes || !isempty(arbitration.retired_controls) ?
        arbitration.ranking_ready : arbitration.ready
    chosen=arbitration.choice
    # Two equal commands can serve different uses. Preserve duplicates and
    # distinguish a compatible service from the selected question.
    return [(;c.question,c.ready,ranked=c.ready && c.question in ranked,
        selected=chosen.source==:program && c.question==chosen.question && c.action==chosen.action,
        served=c.ready && c.action==chosen.action && c.question in arbitration.served)
        for c in arbitration.candidates if c.source==:program && c.subject==p.subject && c.action==p.action]
end

function goal_producer_record(audit,ref,obs,history,meters,coordinates,programs_pending,arbitration)
    isempty(audit.inputs) && return (;version=1,context=(;before=ref),programs_pending,audit.inputs)
    choice=arbitration.choice
    context=(;before=ref,frame=frame_key(last(obs.frames)),obs.available_actions,history=copy(history),
        meters=goal_meter_source.(meters),coordinates,successor_menu=nothing)
    selected=(;choice.action,choice.question,choice.source)
    return (;version=1,context,programs_pending,audit.inputs,audit.pending,audit.rules,audit.profiles,
        audit.commands,audit.evaluations,programs=[merge(p,(votes=goal_program_votes(p,arbitration),)) for p in audit.programs],selected)
end

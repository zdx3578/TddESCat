# A regulation decision is made after dispatch. It can propose a new
# experiment only on a later ticket. Its target is the final image-change
# bit, never progress, object identity or permission to control an action.
const REGULATION_EXPERIMENT_VERSION = 1

function regulation_candidate(previous)
    plan=get(previous,:regulation,nothing)
    (isnothing(plan) || plan.reason!=:revised || isnothing(get(previous,:regulation_result,nothing))) && return nothing
    base=plan.rates.reference
    alternative=plan.rates[plan.policy]
    delta=alternative.changes*base.observations-base.changes*alternative.observations
    !iszero(delta) && all(r->0<=r.changes<=r.observations && r.observations>0,(base,alternative)) ||
        error("Non-distinct regulation experiment")
    scope=service_question_key(:regulation,(previous.command,previous.signal,plan.reference,plan.policy,sign(delta)))
    return (;scope,previous.signal,plan.reference,plan.policy,base,alternative)
end

function regulation_research(memory,before,obs,groups;confirmation=nothing)
    empty(reason,previous=nothing)=(;status=reason,previous,probe=nothing)
    memory.head==before && !isempty(memory.prefix) || return empty(:no_feedback)
    last(memory.prefix).event==before || error("Regulation monitor crossed the public predecessor")
    deferred=nothing
    measured=Dict(r.regulation_test.scope=>r.regulation_test for r in memory.prefix if hasproperty(r,:regulation_test))
    roots=Set{String}()
    for row in Iterators.reverse(memory.prefix)
        candidate=get(row,:regulation_candidate,nothing)
        isnothing(candidate) && continue
        source=row.event
        group=confirmation_group(groups,source)
        if isnothing(group)
            isnothing(deferred) && (deferred=empty(:unknown_group,source))
            continue
        end
        group in roots && continue
        push!(roots,group)
        id,x,y=row.command
        h,w=size(last(obs.frames))
        if id ∉ 1:6 || id ∉ obs.available_actions || id==6 && !(0<=x<w && 0<=y<h)
            isnothing(deferred) && (deferred=empty(:unavailable,source))
            continue
        end
        action=Dict("id"=>id)
        if id==6
            action["x"]=x
            action["y"]=y
        end
        action_key(action)==row.command || error("Invalid prior public command")
        # A scheduled confirmation would place this command in the old
        # group. Keep the opportunity until the next eligible decision.
        if !isnothing(confirmation) && confirmation.action==action
            isnothing(deferred) && (deferred=empty(:awaiting_independence,source))
            continue
        end
        if haskey(measured,candidate.scope)
            answer=measured[candidate.scope]
            status=answer.outcome==:alternative ? :retained : answer.outcome==:reference ? :suspended : :tied
            isnothing(deferred) && (deferred=empty(status,answer.event))
            continue
        end
        probe=(;before,source,group,action,candidate...)
        return (;status=:offered,previous=nothing,probe)
    end
    return isnothing(deferred) ? empty(:no_revision) : deferred
end

function regulation_intervention(study,sequence,excluded)
    if study.status==:offered && sequence===excluded
        return (;status=:withheld,previous=study.probe.source,probe=nothing)
    end
    return study
end

function regulation_offer(research)
    probe=research.probe
    research.status==:offered && !isnothing(probe) || error("Missing regulation experiment")
    return (;probe.action,definition=probe.scope,identity=("regulation",probe.scope,probe.source),
        reason="test_regulated_change",regulation_probe=probe)
end

function read_regulation_test(contracts,verdict,event,groups)
    committed=[c for c in contracts if hasproperty(c,:regulation_probe)]
    isempty(committed) && return nothing
    c=only(committed)
    p=c.regulation_probe
    ref=event["event_id"]
    c.action==p.action==event["action"] && c.before_ref==p.before==event["before_ref"] &&
        confirmation_group(groups,p.source)==p.group && !isnothing(p.group) && ref ∉ (p.source,p.group,p.before) && verdict.event==ref &&
        isempty(c.queries) && !hasproperty(c,:control_use) || error("Detached regulation readout")
    group=confirmation_group(groups,ref)
    changed=isnothing(verdict.changed) ? nothing : !iszero(verdict.changed)
    base=operator_loss(p.base,changed)
    alternative=operator_loss(p.alternative,changed)
    outcome=if isnothing(changed) || isnothing(group)
        :unread
    elseif group!=ref
        :dependent
    else
        a=alternative.numerator//alternative.denominator
        b=base.numerator//base.denominator
        a<b ? :alternative : a>b ? :reference : :tie
    end
    return (;c.question,p.scope,p.before,p.source,event=ref,group,changed,base,alternative,outcome)
end

function regulation_question(contract,result,event)
    result.question==contract.question && result.scope==contract.regulation_probe.scope &&
        result.event==event || error("Changed regulation experiment identity")
    result.outcome==:unread && return (:pending,:regulation_unread)
    result.outcome==:dependent && return (:pending,:regulation_training_group)
    result.outcome in (:alternative,:reference,:tie) || error("Unknown regulation test result")
    return (:resolved,:regulation_compared)
end

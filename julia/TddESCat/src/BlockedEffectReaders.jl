# A blocked joint interpretation can still support individual public
# experiments. The requested predicates are observational: nonempty,
# non-increasing and no transient depletion. They grant no resource model.
function blocked_effect_requirements(evidence)
    requests=NamedTuple[]
    for e in evidence.effects
        i=e.port
        purpose=e.family=="translation" ? "support_contrast" : "observed_value"
        push!(requests,effect_requirement(i,:exact;reason=purpose))
        (hasproperty(e,:contract) || hasproperty(e,:value_contract)) || continue
        push!(requests,effect_requirement(i,:threshold;lower=1,reason="nonempty"))
        push!(requests,effect_requirement(i,:interval;lower=0,upper=e.binding.before,reason="no_increase"))
        if e.binding.before>0
            push!(requests,effect_requirement(i,:maintain;lower=1,reason="sampled_non_depletion"))
        end
    end
    return requests
end

function blocked_effect_probe(rule,e,part,frame)
    isnothing(part) && return nothing
    if e.family=="translation" && !isnothing(e.expected) && e.expected!=(0,0) &&
            !hasproperty(part,:entry_alternatives) && visible_support(frame,part.basis)
        x,y=e.expected
        target=[(a+x,b+y,c) for (a,b,c) in part.basis]
        all(c->checkbounds(Bool,frame,c[2]+1,c[1]+1),target) && !visible_support(frame,target) || return nothing
        return (;kind="support",source=part.basis,target)
    elseif hasproperty(e,:contract) || hasproperty(e,:value_contract)
        binding=numeric_read_contract(rule.effects[e.port],part;value_only=true)
        alternatives=[(;b.definition,b.value) for b in e.branches if b.applicable=="proven" && !isnothing(b.value)]
        return (;kind="quantity_samples",binding,alternatives)
    elseif e.family in ("pigment","selection")
        return (;kind=e.family,source=part.basis)
    end
    return nothing
end

function blocked_effect_plan!(batch,r,evidence,action,obs;goals=(),reads=nothing)
    requests=blocked_effect_requirements(evidence)
    isempty(goals) || append_meter_goal_uses!(requests,reads,goals,evidence)
    projection=project_effect_readers(evidence,requests)
    ports=NamedTuple[]
    for (e,part) in zip(evidence.effects,r.result.fragments)
        probe=blocked_effect_probe(r.rule,e,part,last(obs.frames))
        id=if !isnothing(probe)
            ref=projection_digest((;batch.before,action,probe))
            get!(batch.readers,ref,(;id=ref,action,probe))
            ref
        end
        # Keep the guard, role and expression version local to this port.
        # Do not include the prefix id or the unrelated sibling's lifetime.
        correlation=get(evidence.joint,:revision,nothing)
        condition=r.condition
        if hasproperty(condition,:ports)
            p=condition.ports[e.port]
            p.port==e.port && p.command==evidence.command && p.rule==evidence.rule ||
                error("Mismatched local condition")
            condition=(;p.version,p.applicable)
        end
        scope=projection_digest((;batch.context,action,r.key,condition,evidence.rule,
            evidence.references,e.port,e.signature,e.binding,e.expected,e.branches,e.reads,
            program=get(e,:expression,nothing),revision=get(get(e,:search,(;)),:grammar_revision,nothing),
            correlation,probe))
        push!(ports,(;scope,reader=id))
    end
    return (;projection,ports)
end

# Reopening a sibling must not turn a previous measurement into a new
# receipt, or reconstruct a joint row from two different interventions.
function effect_trial_verdict(q,expected,value)
    return isnothing(value) ? :unread : q.reason=="support_contrast" ?
        (value ? :supported : :refuted) : isnothing(expected) ? :observed :
        value==expected ? :supported : :refuted
end

function confirmed_effect_answer(key,event,check)
    check.verdict==:unread && error("Cannot save an unread effect")
    payload=(;key,event,check.value,check.verdict)
    return (;payload...,seal=response_digest(payload))
end

function recheck_effect_answer(answers,key,event,projection)
    saved=get(answers,key,nothing)
    isnothing(saved) && return nothing
    saved==confirmed_effect_answer(key,event,saved) || error("Changed effect reading or source")
    # The same evidence can be projected under a different guarantee.
    # Only retire a reader if it still answers this exact question.
    effect_trial_verdict(projection.requirement,projection.value,saved.value)==saved.verdict || return nothing
    return saved
end

# A paid but unread attempt sleeps at this specific public input. A change
# to the prior command or ordered samples can wake it. A fulfilled use is
# retired under the exact role/version above, independently of its siblings.
function bind_effect_duties(binding,prior,history)
    duties=NamedTuple[]
    active=String[]
    resolved=isnothing(prior) ? nothing : get(prior,:resolved,nothing)
    tried=isnothing(prior) ? nothing : get(prior,:tried,nothing)
    answers=isnothing(prior) ? nothing : get(prior,:effect_answers,nothing)
    used=String[]
    for (rejection,r) in enumerate(binding.rejections)
        hasproperty(r,:plan) || continue
        for (use,a) in enumerate(r.plan.projection.answers)
            p=r.plan.ports[a.requirement.port]
            key=response_digest((;p.scope,a.requirement))
            attempt=response_digest((;key,history))
            answer=isnothing(resolved) ? nothing : get(resolved,key,nothing)
            trial=isnothing(tried) ? nothing : get(tried,attempt,nothing)
            saved=isnothing(p.reader) || isnothing(answer) || isnothing(answers) ? nothing :
                recheck_effect_answer(answers,key,answer,a)
            # Old snapshots lacking the measured value need a fresh check.
            status=isnothing(p.reader) ? :unbound : !isnothing(saved) ? :resolved :
                isnothing(answer) && !isnothing(trial) ? :waiting : :due
            status==:due && push!(active,p.reader)
            previous=status==:resolved ? answer : status==:waiting ? trial : nothing
            duty=(;rejection,use,key,attempt,status,previous)
            if !isnothing(saved)
                duty=merge(duty,(;rechecked=saved))
                push!(used,answer)
            end
            push!(duties,duty)
        end
    end
    isempty(duties) && return binding
    return merge(binding,(;duties,readers=sort!(unique!(active)),reads=sort!(union(binding.reads,used))))
end

function read_effect_probe(probe,before,after,groups,after_groups,boundary,cache)
    boundary.history==:continuous || return (;status="interrupted",value=nothing,excluded=String[])
    if probe.kind=="quantity_samples"
        b=probe.binding
        first_value=frozen_numeric_value(b,last(before.frames),groups)
        samples=map(eachindex(after.frames)) do i
            first_value==b.before || return nothing
            gs=if b.family=="count"
                i==length(after.frames) ? after_groups : get!(() -> public_components(after.frames[i]),cache,i)
            end
            frozen_numeric_value(b,after.frames[i],gs)
        end
        observed=last(samples)
        isnothing(observed) && return (;status="unread",value=samples,excluded=String[])
        excluded=sort!(unique(a.definition for a in probe.alternatives if a.value!=observed))
        status=isempty(probe.alternatives) || isempty(excluded) ? "observed" :
            any(a->a.value==observed,probe.alternatives) ? "separated" : "neither"
        return (;status,value=samples,excluded)
    end
    value=if probe.kind=="pigment"
        pixels=effect_points(probe.source)
        matches=filter(s->effect_points(s)==pixels,after_groups)
        length(matches)==1 ? Int(first(only(matches))[3]) : nothing
    elseif probe.kind=="selection"
        targets=enclosure_pairs(after_groups)
        length(targets)==1 ? anchor(only(targets).target) : nothing
    else
        error("Unsupported effect experiment")
    end
    return (;status=isnothing(value) ? "unread" : "observed",value,excluded=String[])
end

# Compare measured exact ports with a single set of original rows. Do not
# fill a missing port from another trial, a support contrast, or an interval.
function match_effect_rows(evidence,measured)
    known=sort!(collect(keys(measured)))
    joint=evidence.joint
    if !joint.complete || isempty(joint.rows) || isempty(known)
        return (;known,matching=Int[],verdict=:unknown)
    end
    matching=collect(eachindex(joint.rows))
    for i in known
        xs=effect_port_values(evidence,evidence.effects[i])
        filter!(j->xs[j]==measured[i],matching)
    end
    verdict=isempty(matching) ? :incompatible : length(known)==length(evidence.effects) ? :compatible : :partial
    return (;known,matching,verdict)
end

function settle_effect_duties(row,b,observations)
    readings=Dict(r.id=>r for r in observations)
    checks=NamedTuple[]
    remaining=Int[]
    measured=Dict{Int,Dict{Int,Any}}()
    for (i,t) in enumerate(b.duties)
        t.status==:resolved && continue
        if t.status!=:due
            push!(remaining,i)
            continue
        end
        plan=b.rejections[t.rejection].plan
        exact=get!(Dict{Int,Any},measured,t.rejection)
        a=plan.projection.answers[t.use]
        q=a.requirement
        id=plan.ports[q.port].reader
        obs=readings[id]
        reading=if q.reason=="support_contrast"
            # Test the stated contrast only. Neither identity nor a unique
            # causal displacement follows from the two visible footprints.
            (;value=isnothing(obs.value) ? nothing : obs.value.moved && !obs.value.original,
                absent=Int[],failing=Int[])
        else
            numeric=b.rejections[t.rejection].evidence.effects[q.port].family in ("measurement","count")
            if isnothing(obs.value)
                (;value=nothing,absent=Int[],failing=Int[])
            else
                read_effect_samples(q,numeric ? obs.value : (obs.value,))
            end
        end
        verdict=effect_trial_verdict(q,a.value,reading.value)
        if verdict!=:unread && q.kind==:exact && q.reason!="support_contrast"
            exact[q.port]=reading.value
        elseif verdict!=:unread && q.reason=="distinguish_goal_rows"
            # The old exact duty may already be retired. Match against the
            # strip actually sampled here, never its boolean or a prior value.
            exact[q.port]=last(obs.value)
        end
        verdict==:unread && push!(remaining,i)
        check=(;duty=i,reading...,verdict)
        rejection=b.rejections[t.rejection]
        condition=get(rejection,:condition,nothing)
        if q.kind==:exact && hasproperty(condition,:ports)
            p=condition.ports[q.port]
            # A sufficient predicate is silent when false. A support
            # observation checks the two footprints, not mover identity.
            forecast=p.applicable!="proven" ? :abstained :
                verdict in (:observed,:unread) ? :unknown : verdict
            check=merge(check,(;forecast,condition_version=p.version))
        end
        push!(checks,check)
    end
    information=any(c->c.verdict!=:unread,checks)
    complete=isempty(remaining)
    status=complete ? query_observation_status(observations,false) : information ? :partial : :unresolved
    # A sampled counterexample can settle maintenance even if the last
    # quantity itself was unread and its exact use was already retired.
    status==:unresolved && information && complete && (status=:observed)
    joint=[(;rejection=i,match_effect_rows(b.rejections[i].evidence,measured[i])...)
        for i in sort!(collect(keys(measured)))]
    return (;row.id,b.readers,status,information,complete,remaining,checks,joint)
end

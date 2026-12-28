# A public response forecast is a separate consumer of the fitted mixture.
# Member learning, entropy, experiment ranking and action permissions keep
# their original inputs. No outcome is available when choosing the reader.
const RESPONSE_CHOICE_VERSION=1

function response_reference(job)
    # Rebuild the already frozen add-one baseline from the fitted prefix.
    # The response-only carrier has no unmeasured effect coordinates.
    col=only(job["targets"])
    target=job["schema"][col]
    target["kind"]=="response" && target["id"]=="public-action-response" &&
        target["domain"]==collect(0:3) || error("Changed public response carrier")
    counts=ones(Int,4)
    seen=Set{String}()
    for sample in job["samples"]
        ref=sample["event"]
        ref in seen && error("Duplicate response construction event")
        push!(seen,ref)
        value=sample["values"][col]
        value isa Int && 0<=value<=3 || error("Invalid public response label")
        counts[value+1]+=1
    end
    !isempty(seen) && issubset(seen,job["construction_events"]) ||
        error("Response baseline outside model construction")
    evidence=counts./sum(counts)
    evidence==job["baseline"] || error("Response reference differs from fitted observations")
    evidence
end

function response_pair(p,job)
    getp(k)=response_field(p,k)
    targets=getp(:targets)
    length(targets)==1 && only(targets)["kind"]=="response" ||
        return (;status="other_carrier")
    isempty(getp(:random)) && isempty(getp(:outside)) && isempty(getp(:unresolved)) ||
        return (;status="unresolved_design")
    active=filter(m->response_field(m,:weight_status)!="excluded",getp(:members))
    !isempty(active) && all(m->response_field(m,:weight_status)=="supported" &&
        response_field(m,:parameter_status)=="qualified" && response_field(m,:forecast)["status"]=="supported",
        active) || return (;status="unresolved_members")
    job["schema"][Int.(job["targets"])]==targets && job["baseline"]==getp(:baseline) ||
        error("Response choice changed its fitted carrier")
    baseline=response_reference(job)
    inputs=[(response_field(m,:id),response_field(m,:posterior_ref),response_field(m,:weight),
             response_field(m,:forecast)["probabilities"]) for m in active]
    all(t->length(t[4])==length(baseline) && !isnothing(normalized_probability_total(t[4])),inputs) &&
        !isnothing(normalized_probability_total([t[3] for t in inputs])) ||
        error("Response choice requires normalized members")
    mixture=[sum(weight*law[i] for (_,_,weight,law) in inputs) for i in eachindex(baseline)]
    # A different image can give exactly the same design. Include every model
    # input and the two frozen laws. Retain stratum for member updates only.
    axes=[getp(k) for k in (:scope,:model_ref,:schema_digest,:question_scope,:action,:conditions,
                            :random,:role,:targets,:weight_version,:baseline)]
    key=response_digest(Any[RESPONSE_CHOICE_VERSION,axes,inputs])
    return (;status="paired",key,baseline,mixture)
end

function response_sources(p,job)
    unique!(String[job["construction_events"];response_field(p,:weight_events);response_field(p,:reads)])
end

function response_withdrawn(p,job,groups,invalid)
    isempty(invalid) && return false
    any(k->response_field(p,k) in invalid,(:model_ref,:scope,:weight_version,:schema_digest,:before_ref)) &&
        return true
    any(r->r in invalid || confirmation_group(groups,r) in invalid,response_sources(p,job))
end

function prior_response_trial(memory,agenda,job,key)
    # Never cross RESET or use a calibration case in its own fitted model.
    for i in length(agenda.samples):-1:max(agenda.start,length(job["construction_events"])+1)
        sample=agenda.samples[i]
        id=relation_ref(sample)
        feedback=get(memory.evaluations,id,nothing)
        isnothing(feedback) && continue
        prior=get(feedback,"response_trial",nothing)
        (isnothing(prior) || prior["key"]!=key || isnothing(prior["revision"])) && continue
        feedback["event"]==id && feedback["qualification"]=="frozen_forecast_on_confirmed_intervention" &&
            prior["observed"]==response_class(sample) && prior["group"]==id && prior["status"]=="separate" &&
            prior["revision"]==response_trial_id(key,id,feedback["prediction"],prior["observed"],prior["next"]) ||
            error("Changed response calibration origin")
        return (;id,prior)
    end
    return nothing
end

function freeze_response_choice(memory,agenda,p,job,gate)
    pair=response_pair(p,job)
    base=(;version=RESPONSE_CHOICE_VERSION,control=false)
    function choice(status;key=nothing,arm=nothing,law=nothing,source=nothing,revision=nothing)
        (;base...,status,key,arm,law,source,revision)
    end
    pair.status=="paired" || return choice(pair.status)
    (;key,baseline,mixture)=pair
    response_withdrawn(p,job,gate.groups,gate.invalid) && return choice("withdrawn";key)
    earlier=prior_response_trial(memory,agenda,job,key)
    raw(status)=choice(status;key,arm="mixture",law=mixture)
    isnothing(earlier) && return raw("untried")
    (;id,prior)=earlier
    prior["group"]==confirmation_group(gate.groups,id) &&
        isdisjoint((id,prior["revision"],prior["before"]),gate.invalid) &&
        isdisjoint(prior["reads"],gate.invalid) || return raw("withdrawn_source")
    # Only the prior group's eligibility against this prefix is known now.
    # The arriving group must be checked separately, after the intervention.
    outside_confirmation_sources(gate.groups,id,response_sources(p,job)) || return raw("dependent_source")
    arm=prior["next"]
    arm in ("reference","mixture") || error("Invalid revision of response forecast")
    choice("read";key,arm,law=arm=="reference" ? baseline : mixture,source=id,revision=prior["revision"])
end

response_trial_id(key,event,prediction,observed,arm)=
    response_digest(Any[RESPONSE_CHOICE_VERSION,key,event,prediction,observed,arm])

function response_losses(pair,arm,label)
    loss(v)=sum((mass-(index==label+1))^2 for (index,mass) in pairs(v))
    original,reference=loss(pair.mixture),loss(pair.baseline)
    arm=="reference" ? (reference,original) : (original,reference)
end

function response_next(arm,deployed,other)
    reference,original=arm=="reference" ? (deployed,other) : (other,deployed)
    # Preserve the original when the difference is only roundoff.
    reference+16eps(Float64)<original ? "reference" : "mixture"
end

function settle_response_choice(memory,agenda,p,job,gate,id,prediction,actual,accuracy)
    choice=p["response_choice"]
    choice["version"]===RESPONSE_CHOICE_VERSION && choice["control"]===false ||
        error("Response choice may not grant control")
    pair=response_pair(p,job)
    group=confirmation_group(gate.groups,id)
    refs=response_field(p,:reads)
    head=(;version=RESPONSE_CHOICE_VERSION,key=choice["key"],group,before=p["before_ref"],reads=refs,
        parent=choice["revision"],arm=choice["arm"],consumer="public_response_brier")
    unresolved(status)=(;head...,status,observed=nothing,loss=nothing,alternative=nothing,next=nothing,revision=nothing)
    if pair.status!="paired"
        choice["status"]==pair.status && all(isnothing(choice[k]) for k in ("key","arm","law","source","revision")) ||
            error("Unresolved circuit supplied a response choice")
        return unresolved(pair.status)
    end
    pair.key==choice["key"] || error("Changed response calibration design")
    if choice["status"]=="withdrawn"
        all(isnothing(choice[k]) for k in ("arm","law","source","revision")) ||
            error("Withdrawn forecast acquired an answer")
        return unresolved("withdrawn")
    end
    refs=response_sources(p,job)
    if choice["status"]=="read"
        earlier=prior_response_trial(memory,agenda,job,pair.key)
        !isnothing(earlier) && earlier.id==choice["source"] &&
            earlier.prior["revision"]==choice["revision"] && earlier.prior["next"]==choice["arm"] ||
            error("Unbound response revision")
        push!(refs,earlier.id)
        isdisjoint((earlier.id,earlier.prior["revision"],earlier.prior["before"]),gate.invalid) &&
            isdisjoint(earlier.prior["reads"],gate.invalid) || return unresolved("withdrawn")
    else
        choice["status"] in ("untried","withdrawn_source","dependent_source") &&
            isnothing(choice["source"]) && isnothing(choice["revision"]) && choice["arm"]=="mixture" ||
            error("Unwitnessed response fallback")
    end
    law=choice["arm"]=="reference" ? pair.baseline : pair.mixture
    choice["law"]==law || error("Changed pre-action probability law")
    (id in gate.invalid || group in gate.invalid || response_withdrawn(p,job,gate.groups,gate.invalid)) &&
        return unresolved("withdrawn")
    label=only(actual)
    !isnothing(accuracy) && label isa Int && 0<=label<=3 || return unresolved("unread")
    deployed,other=response_losses(pair,choice["arm"],label)
    # Compare the consumed forecast to its frozen alternative. A loss can
    # reverse a previous fallback on the next identical, independent trial.
    status=assess_source_independence(gate.groups,id,refs).status
    status==:separate && group!=id && (status=:repeat)
    next=status==:separate ? response_next(choice["arm"],deployed,other) : nothing
    revision=isnothing(next) ? nothing : response_trial_id(pair.key,id,prediction,label,next)
    (;head...,status=string(status),observed=label,loss=deployed,alternative=other,next,revision)
end

function verify_restored_response(prior,groups,p,job,row,feedback)
    choice,trial=p["response_choice"],feedback["response_trial"]
    id=relation_ref(row)
    choice["control"]===false && trial["version"]===choice["version"]===RESPONSE_CHOICE_VERSION &&
        choice["key"]==trial["key"] && trial["parent"]==choice["revision"] &&
        choice["arm"]==trial["arm"] && trial["before"]==p["before_ref"] && trial["reads"]==p["reads"] &&
        trial["group"]==confirmation_group(groups,id) && trial["consumer"]=="public_response_brier" ||
        error("Restored response trial lost its pre-action scope")
    pair=response_pair(p,job)
    if isnothing(trial["loss"])
        expected=pair.status=="paired" ? ("withdrawn","unread") : (pair.status,)
        trial["status"] in expected && all(isnothing(trial[k]) for k in ("alternative","revision","next","observed")) ||
            error("Unscored response acquired a revision")
        return
    end
    label=response_class(row)
    arm=choice["arm"]
    pair.status=="paired" && pair.key==choice["key"] && arm in ("reference","mixture") &&
        choice["law"]==(arm=="reference" ? pair.baseline : pair.mixture) &&
        feedback["actual"]==[label] && trial["observed"]==label ||
        error("Restored response changed its forecast or observation")
    sources=response_sources(p,job)
    if choice["status"]=="read"
        origin=choice["source"]
        parent=prior.evaluations[origin]["response_trial"]
        parent["revision"]==choice["revision"] && parent["next"]==arm && parent["key"]==pair.key &&
            outside_confirmation_sources(groups,origin,sources) || error("Changed restored response parent")
        push!(sources,origin)
    else
        arm=="mixture" && isnothing(choice["source"]) && isnothing(choice["revision"]) ||
            error("Unbound restored response fallback")
    end
    status=assess_source_independence(groups,id,sources).status
    status==:separate && trial["group"]!=id && (status=:repeat)
    deployed,other=response_losses(pair,arm,label)
    next=status==:separate ? response_next(arm,deployed,other) : nothing
    version=isnothing(next) ? nothing : response_trial_id(pair.key,id,feedback["prediction"],label,next)
    trial["status"]==string(status) && trial["loss"]==deployed && trial["alternative"]==other &&
        trial["next"]==next && trial["revision"]==version || error("Changed restored response trial")
end

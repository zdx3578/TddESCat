# Choose among conditional predictions of the SAME paid outcome. No
# evidence about an alternative command is available here. A failed lookup
# explicitly retains the reference and cannot by itself justify a switch.
function regulatory_rates(j)
    isnothing(j.history) && return nothing
    p=j.projection
    reference=isnothing(p) ? j.history : something(p.internal,p.history)
    point=j.ports.status=="forecast" ? (observations=1,changes=Int(any(j.ports.emitted))) : nothing
    return (;reference,conditioned=j.conditioned,arguments=isnothing(p) ? nothing : p.external,
        history=j.history,point)
end

function regulatory_answers(rates)
    return map(values(rates)) do rate
        r=something(rate,rates.reference)
        r.changes//r.observations
    end
end

function regulatory_profile(rates,answers,ports)
    available=map(!isnothing,values(rates))
    agreement=Bool[answers[i]==answers[j] for i in eachindex(answers) for j in i+1:length(answers)]
    return (available,agreement,ports.emitted,ports.kinds,ports.modes,ports.lengths,ports.status)
end

function regulatory_keys(rows,choices)
    # The joint solver visits the empty key first. Do not materialize
    # candidate columns while the previous comparisons share a solution.
    isempty(common_choices(choices,eachindex(rows))) || return [Int[]]
    columns=Vector{Int}[]
    for k in eachindex(first(rows).profile)
        # Canonical class numbers, not a numerical order on programs.
        push!(columns,Int[findfirst(q->q.profile[k]==r.profile[k],rows) for r in rows])
    end
    search=joint_refinements(columns,choices)
    search.status=="limited" && error("Seven comparison columns exceeded the joint search space")
    return search.minimal
end

function regulatory_readings(rows,profile)
    isempty(rows) && return NamedTuple[]
    choices=[Set(r.winners) for r in rows]
    readings=NamedTuple[]
    for key in regulatory_keys(rows,choices)
        matches=findall(r->all(k->r.profile[k]==profile[k],key),rows)
        eligible=Int[]
        if !isempty(matches)
            shared=common_choices(choices,matches)
            for k in sort!(collect(shared))
                (k==1 || any(i->rows[i].distinct[k],matches)) && push!(eligible,k)
            end
        end
        push!(readings,(;key,matches,eligible))
    end
    return readings
end

function regulatory_selection(prefix,frozen,rates,answers)
    reference=isnothing(frozen.projection) ? :history : frozen.projection.route==:projection ? :projection : :window
    rows=NamedTuple[]
    for r in prefix
        r.command[1]==frozen.command[1] || continue
        trial=get(r,:preference,nothing)
        isnothing(trial) || trial.reference!=reference || push!(rows,trial)
    end
    readings=regulatory_readings(rows,regulatory_profile(rates,answers,frozen.ports))
    eligible=Int[i for i in eachindex(answers) if !isnothing(rates[i]) &&
        all(r->i in r.eligible,readings)]
    chosen=1
    reason=if isempty(rows)
        :no_trial
    elseif isempty(readings)
        :conflict
    elseif isempty(eligible)
        :no_consensus
    elseif 1 in eligible
        :retained
    elseif !allequal(answers[i] for i in eligible)
        :ambiguous
    else
        chosen=first(eligible)
        answers[chosen]==first(answers) ? :equivalent : :revised
    end
    return (;version=1,reference,events=[r.event for r in rows],rates,readings,policy=keys(rates)[chosen],reason)
end

function regulate_operator(memory,frozen)
    rates=regulatory_rates(frozen)
    if !isnothing(rates)
        answers=regulatory_answers(rates)
        if !allequal(answers)
            prefix=memory.head==frozen.before ? memory.prefix : NamedTuple[]
            measured=@timed regulatory_selection(prefix,frozen,rates,answers)
            price=(elapsed_ns=compression_ns(measured),allocated=measured.bytes)
            return merge(frozen,(regulation=merge(measured.value,(;price)),))
        end
    end
    return merge(frozen,(regulation=nothing,))
end

function regulatory_result(plan,changed)
    (isnothing(plan) || isnothing(changed)) && return nothing
    answers=regulatory_answers(plan.rates)
    best=changed ? maximum(answers) : minimum(answers)
    winners=Int[i for i in eachindex(answers) if answers[i]==best]
    return (;winners,reference=operator_loss(plan.rates.reference,changed),
        selected=operator_loss(plan.rates[plan.policy],changed))
end

function regulatory_trial(row)
    result=get(row,:regulation_result,nothing)
    isnothing(result) && return nothing
    rates=row.regulation.rates
    answers=regulatory_answers(rates)
    profile=regulatory_profile(rates,answers,row.ports)
    return (;row.event,row.regulation.reference,profile,result.winners,distinct=map(!=(first(answers)),answers))
end

# One unit of empirical mass per independent confirmation group. A group
# is indivisible across the chronological fit and check subsets.
function successor_frequencies(partition,sequences,groups,cutoff;invalid=())
    length(partition)>1 && allunique(successor_key.(partition)) || return nothing
    events=Dict{String,Tuple{String,Int}}()
    order=Dict{String,Tuple{Int,Int}}()
    used=Set{Int}()
    for (i,outcome) in pairs(partition)
        isempty(outcome.sources) && return nothing
        for source in outcome.sources
            (;before,event)=source
            group=confirmation_group(groups,event)
            at=get(sequences,event,0)
            !isnothing(group) && strict_integer(at) && 0<at<cutoff && before!=event &&
                isdisjoint((before,event,group),invalid) || return nothing
            if haskey(events,event)
                events[event]==(before,i) || return nothing
                continue
            end
            at in used && return nothing
            push!(used,at)
            events[event]=(before,i)
            old=get(order,group,(at,i))
            old[2]==i || return nothing
            order[group]=(min(old[1],at),i)
        end
    end
    samples=[(;group,sequence=at,outcome=i) for (group,(at,i)) in order]
    sort!(samples;by=s->s.sequence)
    split=length(samples)÷2
    fit,check=zeros(Int,length(partition)),zeros(Int,length(partition))
    for (j,r) in pairs(samples)
        counts=j<=split ? fit : check
        counts[r.outcome]+=1
    end
    weights=Dict(i=>(fit[i]+check[i])//length(samples) for i in eachindex(fit))
    return (;samples,fit,check,weights)
end

# Re-open the chronological split at each reader. An alias or a withdrawn
# confirmation group must not survive in a cached vector of pooled weights.
function valid_goal_split(proof;invalid=())
    all(k->hasproperty(proof,k),(:samples,:partition,:fit,:check,:cutoff)) || return false
    n=length(proof.samples)
    width=length(proof.partition)
    n>0 && width>1 && width==length(proof.fit)==length(proof.check) || return false
    strict_integer(proof.cutoff) && all(strict_integer,proof.fit) && all(strict_integer,proof.check) || return false
    events=Dict{String,Tuple{String,Int}}()
    for (i,branch) in pairs(proof.partition)
        isempty(branch.sources) && return false
        for (;before,event) in branch.sources
            before!=event && isdisjoint((before,event),invalid) &&
                get!(events,event,(before,i))==(before,i) || return false
        end
    end
    length(events)>=n || return false
    origins=Set{String}()
    fit,check=zeros(Int,width),zeros(Int,width)
    previous=0
    for (j,s) in pairs(proof.samples)
        s.group isa String && !isempty(s.group) && s.group ∉ origins && s.group ∉ invalid &&
            strict_integer(s.sequence) && previous<s.sequence<proof.cutoff &&
            strict_integer(s.outcome) && 1<=s.outcome<=width &&
            (!haskey(events,s.group) || events[s.group][2]==s.outcome) || return false
        push!(origins,s.group)
        previous=s.sequence
        counts=j<=n÷2 ? fit : check
        counts[s.outcome]+=1
    end
    return fit==proof.fit && check==proof.check
end

function verified_goal_weights(proof,weights)
    !isnothing(weights) && valid_goal_split(proof) || return nothing
    n=length(proof.samples)
    n>0 && length(weights)==length(proof.partition)==length(proof.fit)==length(proof.check) || return nothing
    for i in eachindex(proof.partition)
        w=get(weights,i,nothing)
        w isa Rational && w==(proof.fit[i]+proof.check[i])//n || return nothing
    end
    return weights
end

# A risk decision can use a measured frequency only when each predicted
# class already had a witness before the independent check interval, and
# both periods meet the same threshold. This is not a guarantee of success.
function supported_goal_risk(answer,distribution;invalid=())
    answer.probability==proven && !isempty(answer.hits) && !isnothing(distribution) || return false
    valid_goal_split(distribution;invalid) && all(>(0),distribution.fit) &&
        answer.threshold isa Rational && 0<answer.threshold<=1 &&
        allunique(answer.hits) && all(i->strict_integer(i) && 1<=i<=length(distribution.fit),answer.hits) ||
        return false
    hits=sum(distribution.fit[i]+distribution.check[i] for i in answer.hits)
    answer.mass isa Rational && answer.mass==hits//length(distribution.samples) || return false
    return all((distribution.fit,distribution.check)) do counts
        sum(counts)>0 && sum(counts[i] for i in answer.hits)//sum(counts)>=answer.threshold
    end
end

"""Reconcile the full pre-cutoff observation partition and the qualified
projections. Alternative proofs of a single frame/menu share its one mass."""
function bind_successor_distribution(evaluated,item,obs,history,observed,sequences,groups;invalid=())
    evaluated.complete && isempty(evaluated.census.refuted) || return nothing
    partition=get(evaluated.census,:partition,nothing)
    isnothing(partition) && return nothing
    isnothing(observed) && return nothing
    actual=get(observed,:groups,nothing)
    !isnothing(actual) && successor_partition(actual)==partition &&
        observed.context==relation_context(obs) && length(history)>=length(observed.history) &&
        Tuple(last(history,length(observed.history)))==Tuple(observed.history) || return nothing
    frequencies=successor_frequencies(partition,sequences,groups,observed.cutoff;invalid)
    isnothing(frequencies) && return nothing
    order=Dict(successor_key(r)=>i for (i,r) in pairs(partition))
    binding=NamedTuple[]
    candidates=collect(item.effect_sources)
    aliases=NamedTuple[]
    supports=Dict{Int,String}()
    assignments=Set{Tuple{Int,Int}}()
    selected=zeros(Int,length(partition))
    for row in evaluated.alternatives
        c,p=row.choice,row.contract
        r=get(p,:receipt_successor,nothing)
        !isnothing(r) && get(r,:partition,nothing)==partition && r.history==observed.history &&
            r.game==obs.game_id && r.context==observed.context && r.cutoff==observed.cutoff &&
            r.level==obs.levels_completed && r.actions==sort(obs.available_actions) &&
            r.action==item.action && r.before==frame_key(last(obs.frames)) &&
            projection_allowed(p;require_actions=true) || return nothing
        key=successor_key(observable_successor(p.frame,p.coverage.next_actions))
        i=get(order,key,0)
        i>0 && r.sources==partition[i].sources && r.after==key[1] && r.next_actions==partition[i].actions &&
            any(s->s.event==r.source,observed.sources) && p.version==semantic_hash([p.id,r]) &&
            isdisjoint((p.training,p.rule,p.mechanism,p.version),invalid) &&
            isdisjoint(p.coverage.reads,invalid) && isdisjoint(p.reads,invalid) || return nothing
        slot=findfirst(x->x===c,candidates)
        isnothing(slot) && return nothing
        (slot,i) in assignments && return nothing
        push!(assignments,(slot,i))
        get!(supports,slot,r.source)==r.source || return nothing
        push!(aliases,(;slot,outcome=i,p.id,p.version,support=r.source))
        if selected[i]==0
            push!(binding,row)
            selected[i]=length(binding)
        end
    end
    all(>(0),selected) && length(supports)==length(candidates) || return nothing
    for (slot,event) in supports
        any((slot,i) in assignments && any(s->s.event==event,g.sources)
            for (i,g) in pairs(partition)) || return nothing
    end
    (;samples,fit,check,weights)=frequencies
    proof=(;version=1,partition,aliases,samples,fit,check,observed.history,observed.cutoff,observed.context,
        game=obs.game_id,level=obs.levels_completed,action=item.action)
    return (;sources=candidates,projections=[binding[i].contract for i in selected],
        review=nothing,distribution=proof,weights)
end

function goal_distribution(knowledge,item,obs,history,evidence)
    reader=get(evidence,:receipt_successors,nothing)
    groups=get(evidence,:confirmation_groups,nothing)
    sequences=get(evidence,:sequence_by_event,nothing)
    any(isnothing,(reader,groups,sequences)) && return nothing
    evaluated=projected_alternatives(knowledge,item,obs,history;state_history=get(item,:state_history,nothing))
    evaluated.complete && hasproperty(evaluated.census,:partition) || return nothing
    observed=reader(obs,item.action,history)
    return bind_successor_distribution(evaluated,item,obs,history,observed,sequences,groups;
        invalid=knowledge.dependencies.invalid)
end

# Separate risk reader for a previously witnessed same-level preparation.
# Keep the original guaranteed query, goal-action identity and evidence.
function probability_preparation(goal,threshold=1//2)
    c=goal.condition
    c.kind in (:observed_context,:joint_public_rows,:role_output,:solid_rectangle) &&
        !hasproperty(c,:quantifier) && goal.level==goal.source_level || return nothing
    threshold isa Rational && 0<threshold<=1 || throw(ArgumentError("Expected a positive exact risk threshold"))
    condition=merge(c,(;quantifier=:probability,threshold,
        risk=(version=1,purpose="empirical_preparation",parent=goal.definition)))
    id=public_preparation_definition(goal.level,goal.source_level,goal.actions,goal.outcome_action,condition,goal.reads)
    return PublicPreparation(id,goal.level,goal.actions,goal.outcome_action,condition,copy(goal.reads),goal.domain,goal.source_level)
end

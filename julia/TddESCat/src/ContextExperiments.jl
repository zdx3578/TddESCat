# A query on ordered public screen edits. Equality of this readout is not
# equality of scenes, of object identities or of hidden states.
function context_readout(pattern;spatial=false)
    isnothing(pattern) && return nothing
    prior,current=pattern.public_before,pattern.public_after
    pattern.boundary==:continuous && !isnothing(prior) && !isempty(pattern.windows) &&
        prior.state==current.state=="NOT_FINISHED" && prior.levels_completed==current.levels_completed ||
        return nothing
    phases=Tuple[]
    moments=Vector{NTuple{4,Int}}[]
    for w in pattern.windows
        w.alignment==:aligned && w.before_size==w.after_size || return nothing
        stats=Dict{Tuple{Int,Int},NTuple{3,Int}}()
        for i in 1:4:length(w.edits)
            x,y,a,b=Int.(w.edits[i:i+3])
            count,sx,sy=get(stats,(a,b),(0,0,0))
            stats[(a,b)]=(count+1,sx+x,sy+y)
        end
        counts=NTuple{3,Int}[]
        signed=NTuple{4,Int}[]
        for (a,b) in sort!(collect(keys(stats)))
            count,sx,sy=stats[(a,b)]
            push!(counts,(a,b,count))
            other,tx,ty=get(stats,(b,a),(0,0,0))
            # Subtraction cancels translation only for equal multiplicities.
            a<b && count==other && push!(signed,(a,b,sx-tx,sy-ty))
        end
        push!(phases,(w.after_size,counts))
        push!(moments,signed)
    end
    summary=semantic_hash((prior.levels_completed,prior.available_actions,current.available_actions,phases))
    basic=(;summary,detail=semantic_hash((summary,moments)))
    spatial || return basic
    # Preserve phase order and the original column-major pixel edits. No
    # identifiers or unobserved state enter this additional public reading.
    return (;basic...,spatial=semantic_hash([Int.(w.edits) for w in pattern.windows]))
end

const CONTEXT_SPAN=16

function context_prefix(agenda,before)
    rows=NamedTuple[]
    i=agenda.previous
    while i>0 && length(rows)<CONTEXT_SPAN
        row=agenda.samples[i]
        effect=row.effects
        effect.event_id==before && effect.action["id"] in 1:6 || break
        readout=context_readout(effect.pattern;spatial=true)
        isnothing(readout) && break
        effect.pattern.event==before && effect.pattern.before==effect.before_id || return NamedTuple[]
        push!(rows,(;event=before,before=effect.before_id,command=action_key(effect.action),readout...))
        i,before=row.preceding,effect.before_id
    end
    return reverse!(rows)
end

# On mixed answers compile a finite predicate for every possible answer.
# Only the selected public columns enter the predicate. No event identifier
# or held-out value is part of the encoding or branch search.
function context_classifier(cases,key;max_work)
    answers=unique(getproperty.(cases,:answer))
    if length(answers)==1
        return (;status=:predicted,expected=only(answers),program=nothing)
    end
    atoms=[(;port,value) for port in eachindex(key) for value in unique([c.key[port] for c in cases])[2:end]]
    bits(k)=Tuple(Int(k[a.port]==a.value) for a in atoms)
    language=[(;name="zero",allowed=[(0,)]),(;name="one",allowed=[(1,)]),(;name="ne",allowed=[(0,1),(1,0)])]
    programs=NamedTuple[]
    matches=String[]
    work=DiscoveryWork(max_work)
    for answer in answers
        positive=unique([bits(c.key) for c in cases if c.answer==answer])
        negative=unique([bits(c.key) for c in cases if c.answer!=answer])
        work.remaining>0 || return (;status=:work_limit)
        result=discover_branches([0,1],positive,negative,language;max_work=work.remaining)
        result.status==:solved || return (;status=result.status)
        work.remaining-=result.work
        branches=only(result.frontier).branches
        push!(programs,(;answer,groups=[b.examples for b in branches]))
        for b in branches
            check=evaluate_product(b.query,[0,1],language,bits(key),work)
            check===:work_limit && return (;status=:work_limit)
            check===:conflict && continue
            push!(matches,answer)
            break
        end
    end
    length(matches)==1 || return (;status=:ambiguous)
    return (;status=:predicted,expected=only(matches),program=(;atoms,programs))
end

"""Learn from the observed right contexts, then bind the left contexts at
a new input. Refit on every use so that a contradiction cannot leave a
previous definition active. The finite horizon is part of the contract."""
context_experiment(rows,command;max_work=20000)=fit_context(rows,command,false,max_work)

# A challenge is evaluated *after* dispatch. Its fitted material has no
# live key or forecast and may never be counted as a successful prediction.
function context_revision(rows,command;max_work=20000)
    length(rows)>=3 && last(rows).command==command || return (;status=:expired)
    return fit_context(rows,command,true,max_work)
end

function context_columns(rows,targets,answers,input,width,fields,work)
    left=contextual_closure([getproperty.(rows,f) for f in fields],
        [(;image=[i==1 ? nothing : i-1 for i in eachindex(rows)])];max_depth=width,work)
    left.status==:work_limit && return (;status=:work_limit)
    reads=[(;values=[t.values[i] for i in targets],cost=1+length(t.path),updatable=true) for t in left.tests]
    # Occurrences are separate ports until full input equality is proven.
    # Only the selected public reads can split a shared summary.
    joint=discover_section([[a] for a in answers],();summaries=fill(input,length(targets)),reads,work)
    joint.status==:solved || return (;status=joint.status)
    selected=left.tests[joint.selected]
    columns=[(;lag=length(t.path),field=string(fields[t.test])) for t in selected]
    return (;status=:solved,selected,columns)
end

function fit_context(rows,command,revision,max_work;probe=false)
    n=length(rows)
    3<=n<=CONTEXT_SPAN || return (;status=:insufficient_history)
    bind_at=revision ? n-1 : n
    input=rows[bind_at].summary
    image=[i<n && rows[i+1].command==command ? i+1 : nothing for i in 1:n]
    cutoff=revision ? n-1 : n-2
    targets=action_contexts(rows,command,bind_at,cutoff)
    isempty(targets) && return (;status=:no_witness)
    work=DiscoveryWork(max_work)
    right=contextual_closure([getproperty.(rows,:detail)],[(;image)];max_depth=1,work)
    right.status==:work_limit && return (;status=:work_limit)
    follow=only(t.values for t in right.tests if t.path==[1])
    width=min(3,first(targets)-1)
    answers=[follow[i] for i in targets]
    revision && allequal(answers) && return (;status=:expired)
    spatial=all(r->hasproperty(r,:spatial),rows)
    joint=context_columns(rows,targets,answers,input,width,(:command,:detail),work)
    if joint.status==:insufficient_reads && spatial
        joint=context_columns(rows,targets,answers,input,width,(:command,:detail,:spatial),work)
    end
    joint.status==:solved || return (;status=joint.status)
    binding(i)=Tuple(t.values[i] for t in joint.selected)
    cases=[(;lead=rows[i].event,event=rows[i+1].event,key=binding(i),answer=follow[i]) for i in targets]
    key=binding(bind_at)
    known=any(c->c.key==key,cases)
    known || probe || return (;status=:new_key)
    # The last input is held out of training. If it is also a response
    # in this cohort, never ignore a fresh contradiction at that boundary.
    if !revision && rows[n-1].summary==input && !isnothing(image[n-1])
        n-1>width && any(c->c.key==binding(n-1) && c.answer==follow[n-1],cases) ||
            return (;status=:new_response)
    end
    work.remaining>0 || return (;status=:work_limit)
    # For an unobserved key, compile on the training domain only. A Boolean
    # encoding could otherwise identify a new value with its default bit.
    classifier=context_classifier(cases,known ? key : first(cases).key;max_work=work.remaining)
    classifier.status==:predicted || return classifier
    training=sort!(unique!([r for i in targets for j in i-width:i+1 for r in (rows[j].before,rows[j].event)]))
    material=(;version=spatial ? 2 : 1,span=CONTEXT_SPAN,input,command,width,selected=joint.columns,
        cases,training,classifier.program)
    if revision
        classifier.expected==last(rows).detail || error("Refinement lost its counterexample")
        return (;status=:refined,definition=semantic_hash(material),material)
    end
    path=action_path(rows)
    dependencies=sort!([path.source;first.(path.edges)])
    expected=known ? classifier.expected : nothing
    obligation=(;before=last(rows).event,definition=semantic_hash(material),material,key,expected,reads=dependencies)
    return (;status=known ? :predicted : :probe,obligation)
end

context_owner(input,command)="change-context/"*semantic_hash((input,command))

# The last paid test, never an unserved offer, can establish a reusable
# definition. Recheck its entire scope at every use, including observations
# made for other questions. Invalidation wins over the local cache.
function register_context!(index,o,reason,event,revision)
    id=context_owner(o.material.input,o.material.command)
    if reason==:context_supported
        hasproperty(o,:rebound) && return
        definition,material=o.definition,o.material
    elseif reason in (:context_refuted,:context_measured)
        forget_consumer!(index,id)
        revision.status==:refined || return
        definition,material=revision.definition,revision.material
    else
        return
    end
    reads=unique([o.reads;event;material.training])
    isdisjoint(reads,index.invalid) || return
    origin=(;kind=:change_context,definition,material,cutoff=event,reason)
    register_consumer!(index,id,origin;reads)
end

"""Reconstruct review eligibility from the paid prefix. A competing
command supplies no observation of the requested transition. Earlier
service contracts consumed the opportunity on the first matching input."""
function first_revision_review(rows,o;until_observed=false)
    rebound=get(o,:rebound,nothing)
    m=o.material
    m.version==2 && !isnothing(rebound) && rebound.reason==:context_refuted &&
        !isnothing(o.expected) && o.before ∉ m.training && o.before==last(rows).event || return false
    cutoff=findfirst(r->r.event==rebound.cutoff,rows)
    !isnothing(cutoff) && cutoff<length(rows) || return false
    for i in cutoff+1:length(rows)-1
        rows[i].summary==m.input || continue
        until_observed && rows[i+1].command!=m.command && continue
        key=Tuple(getproperty(rows[i-c.lag],Symbol(c.field)) for c in m.selected)
        key==o.key && return false
    end
    return true
end

function active_context(index,rows,command;max_work=20000,until_observed=false)
    id=context_owner(last(rows).summary,command)
    entry=get(index.owners,id,nothing)
    if id in index.invalid || any(r->r.event in index.invalid || r.before in index.invalid,rows)
        return (;status=:withdrawn)
    end
    result=fit_context(rows,command,false,max_work;probe=true)
    isnothing(entry) && return result
    prior=entry.origin
    m=prior.material
    semantic_hash(m)==prior.definition && m.input==last(rows).summary && m.command==command ||
        error("Published context changed")
    # Do not carry a definition across a reset, an expired window, an
    # intervening contradiction or an input outside its trained language.
    if result.status in (:predicted,:probe)
        o=result.obligation
        current=o.material
        if prior.cutoff!=o.before && prior.cutoff in o.reads && issubset(entry.reads,o.reads) &&
                m.width==current.width && m.selected==current.selected &&
                issubset(m.cases,current.cases) && all(current.cases) do c
                    any(p->p.key==c.key && p.answer==c.answer,m.cases)
                end
            rebound=(;prior.cutoff,prior.reason)
            obligation=merge(o,(;material=m,prior.definition,rebound))
            if first_revision_review(rows,obligation;until_observed)
                obligation=merge(obligation,(;revision_review=true))
            end
            return (;result.status,obligation)
        end
    end
    return result
end

function context_transfer_offers(agenda,obs,decision,before;until_observed=false)
    offers=NamedTuple[]
    rows=context_prefix(agenda,before)
    length(rows)>=3 || return offers
    agenda.samples[agenda.previous].next_context==relation_context(obs) || return offers
    commands=Set(r.command for r in rows[2:end-1])
    for item in decision.ranked
        command=action_key(item.action)
        command in commands && first(command) in obs.available_actions || continue
        live=get(decision,:recursive_discovery_version,0)>=4
        result=live ? active_context(agenda.transitions.dependencies,rows,command;until_observed) : context_experiment(rows,command)
        if result.status ∉ (:predicted,:probe)
            if live && result.status!=:no_witness
                push!(decision.discovery_obligations,(;kind=:context_gap,before,command,
                    input=last(rows).summary,status=result.status,reads=getproperty.(rows,:event)))
            end
            continue
        end
        o=result.obligation
        push!(offers,(;item.action,intent=:test_context_transfer,tests=NamedTuple[],o.reads,obligation=o))
    end
    return offers
end

function context_source_review(groups,event,training,actual,expected)
    source=assess_source_independence(groups,event,training)
    outcome=isnothing(actual) ? :unread : isnothing(expected) ? :measurement :
        expected==actual ? :agreement : :conflict
    review=outcome==:unread ? :repeat_read : source.status==:separate ? nothing :
        outcome==:conflict ? :recheck_conflict : source.status==:unknown ? :resolve_sources : :independent_repeat
    return (;source,outcome,review)
end

function context_transfer_readings(contracts,pattern,groups,event,action;agenda=nothing,retain=false,source_review=true)
    results=Dict{String,NamedTuple}()
    for c in contracts
        q=get(c,:public_query,nothing)
        get(something(q,(;)),:kind,nothing)==:context_transfer || continue
        o=q.obligation
        o.before==c.before_ref && c.action==action && action_key(action)==o.material.command &&
            o.definition==semantic_hash(o.material) || error("Context experiment changed after dispatch")
        !isnothing(pattern) && (pattern.event!=event || pattern.before!=o.before) &&
            error("Context experiment changed its public source")
        observed=context_readout(pattern)
        actual=isnothing(observed) ? nothing : observed.detail
        assessed=context_source_review(groups,event,o.material.training,actual,o.expected)
        outside=assessed.source.status==:separate
        reason=isnothing(actual) ? :context_unread :
            !outside && source_review ? (assessed.source.status==:unknown ? :context_missing_sources : :context_overlap) :
            !outside ? :context_training_group :
            isnothing(o.expected) && retain ? :context_measured :
            actual==o.expected ? :context_supported : :context_refuted
        evidence=(;o.definition,actual,outside)
        source_review && (evidence=merge(evidence,assessed))
        revision=nothing
        if reason in (:context_refuted,:context_measured) && !isnothing(agenda)
            rows=context_prefix(agenda,event)
            revision=context_revision(rows,o.material.command)
            evidence=merge(evidence,(revision=(;retired=o.definition,cutoff=event,revision...),))
        end
        retain && register_context!(agenda.transitions.dependencies,o,reason,event,revision)
        results[c.question]=(;status=isnothing(actual) || source_review && !outside ? :pending : :resolved,reason,observed=evidence)
    end
    return results
end

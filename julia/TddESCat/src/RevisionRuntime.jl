# Each confirmation group votes at most once for an independent method.
# Multiple consumers of the same demonstration can never prove each other.
function witness_revision!(knowledge,history,receipt,item,plan,event,group,query,actual,site,programs)
    if plan.version===8 && event==group && fibre_candidate(item,programs)
        get!(history.fibre.verified,(item.id,site),(;event,plan.before,sequence=plan.sequence))
    end
    if plan.version>=7 && !isnothing(item.method) && item.new_role && item.purpose===:aggregate
        get!(history.ordered.supported,(item.id,site),(;event,plan.before,group,at=2plan.sequence+1,actual))
    end
    item.checked && return
    history.active[item.id]=merge(item,(;checked=true))
    item.origin===:generated && return
    deps=sort!(unique(String[item.dependencies;item.groups;group;plan.before]))
    # The result at this one member is the witness. Other members, even
    # those with the same pre-action read, retain their separate verdicts.
    scope=response_digest((;reader=item.scope,site))
    r=(;item.at,scope,item.events,test=event,issued=2plan.sequence,settled=2plan.sequence+1,
        item.old,item.new,item.rows,item.target,query,actual,item.ports,phase=:before,effect=:pure,
        dependencies=deps,item.purpose,item.failure)
    plan.version>=3 && (r=merge(r,(;learn_bindings=true)))
    revision_verdict(r)===:observed || error("Invalid independent witness")
    if plan.version>=7 && !isempty(history.ordered.requests) &&
            isnothing(item.parent) && isnothing(item.failure) && length(item.ports)==1
        push!(history.ordered.witnesses,r)
    end
    key=response_digest((;item.parent,arity=length(item.ports)))
    pending=get!(Vector{NamedTuple},history.waiting,key)
    roots=revision_roots_for(r)
    filter!(p->isdisjoint(revision_roots_for(p),knowledge.dependencies.invalid),pending)
    for p in pending
        isdisjoint(revision_roots_for(p),roots) || continue
        published=publish_revision!(knowledge,p,r;parent=item.parent)
        if published.status in (:published,:reproved)
            push!(receipt.publications,(;published...,demonstrations=[p.scope,r.scope]))
            empty!(pending)
            return
        end
    end
    all(s->s.test!=event,pending) && push!(pending,r)
end

function revision_refutation!(knowledge,history,receipt,item,plan,event,group,query,actual,expected,members,frame)
    plan.version<4 && isnothing(item.method) && return
    prior=item.ports
    failure=(;parent=item.definition,issued=2plan.sequence,settled=2plan.sequence+1,
        row=length(item.rows)+1,event,expected,ports=prior,program=term_shape(item.new))
    deps=sort!(unique(String[item.dependencies;plan.before]))
    repair=(;events=[item.events;event],groups=[item.groups;group],dependencies=deps,
        at=2plan.sequence+1,rows=[item.rows;[query]],target=[item.target;actual],members,
        item.purpose,ports=prior,parent=item.method,failure)
    item.purpose===:aggregate && (repair=merge(repair,(;item.binding)))
    haskey(item,:sensors) && (repair=merge(repair,(;item.sensors)))
    revision_attempt!(knowledge,history,receipt,repair,frame)
end

# Members with the same demonstration stay grouped. If their outputs
# diverge, withdraw just the affected projection and use each distinct
# counterexample once. The held-out result is never silently re-labelled.
function settle_revision_calls!(knowledge,history,receipt,plan,frame,after,event,group,eligible,answers,profile)
    lost=Dict{String,Vector{Int}}()
    programs=repair_programs()
    for call in Iterators.flatten((plan.calls,get(plan,:challenges,())))
        denied=haskey(call,:reason)
        id=call.id
        item=get(history.active,id,nothing)
        valid=eligible && !isnothing(item) && id ∉ knowledge.dependencies.invalid &&
            group ∉ item.groups && event ∉ item.events && isdisjoint((group,event),item.teaching)
        outcomes=Dict{Tuple,Vector{Int}}()
        for n in call.members
            status=:unknown
            actual=nothing
            query=()
            if valid && (item.purpose!==:aggregate || haskey(answers,(:aggregate,item.rows[1][1],n)))
                actual=item.purpose===:terminal ? revision_at(after,n) :
                    answers[(item.purpose,item.rows[1][1],n)]
                status=call.expected==actual ? :supported : :refuted
                if status===:refuted
                    query=Tuple(revision_inputs(frame,n,plan.command,history.previous.command,item,profile))
                end
            end
            push!(get!(Vector{Int},outcomes,(status,actual,query)),n)
        end
        for key in sort!(collect(keys(outcomes)))
            (status,actual,query)=key
            members=outcomes[key]
            proposed=!isnothing(call.method)
            unseen=proposed && status!==:unknown && item.unseen
            new_role=proposed && status!==:unknown && item.new_role
            use=(;id,call.method,call.generation,call.purpose,call.expected,actual,status,unseen,new_role,members)
            new_role && (use=merge(use,(;item.cross_purpose)))
            if denied
                # The old prediction was screened before issue. It can
                # justify a repair after independent payment, never a vote
                # or positive teaching demonstration.
                expected=call.answer.expected
                replacement=isnothing(expected) ? :open : status===:unknown ? :unknown :
                    expected==actual ? :supported : :refuted
                push!(receipt.challenges,merge(use,(;replacement)))
                status===:supported && continue
            else
                push!(receipt.uses,use)
            end
            if status===:supported
                row=revision_inputs(frame,first(members),plan.command,history.previous.command,item,profile)
                witness_revision!(knowledge,history,receipt,history.active[id],plan,event,group,row,actual,first(members),programs)
            elseif status===:refuted
                append!(get!(Vector{Int},lost,id),members)
                revision_refutation!(knowledge,history,receipt,item,plan,event,group,collect(query),
                    actual,call.expected,members,frame)
            end
        end
    end
    for id in sort!(collect(keys(lost)))
        item=history.active[id]
        rest=setdiff(item.members,lost[id])
        if isempty(rest)
            invalidate_dependents!(knowledge.dependencies,(id,))
            delete!(history.active,id)
        else
            history.active[id]=merge(item,(;members=rest))
        end
        push!(receipt.withdrawn,(;id,members=sort!(lost[id]),closed=isempty(rest),cause=:refutation))
    end
end

function discover_revision_requests!(knowledge,history,receipt,plan,frame,after,event,group,delta,issued=nothing)
    prev=history.previous
    prev.group==group && return
    blocked=Set{Tuple{Int,Int}}()
    for item in values(history.active),n in item.members
        !isnothing(issued) && item.at<2plan.sequence+1 && (item.id,n) ∉ issued && continue
        item.purpose===:terminal && push!(blocked,(n,first(first(item.rows))))
    end
    clashes=Dict{Tuple,Vector{Int}}()
    for n in sort!(collect(keys(delta)))
        haskey(prev.delta,n) && continue
        (n,delta[n]) in blocked && continue
        old=revision_observation(frame,n,prev.command,prev.earlier;delta=prev.delta)
        new=revision_observation(frame,n,plan.command,prev.command)
        actual=revision_at(after,n)
        push!(get!(Vector{Int},clashes,(Tuple(old),Tuple(new),actual)),n)
    end
    for key in sort!(collect(keys(clashes)))
        (old,new,actual)=key
        members=clashes[key]
        dependencies=String[prev.before]
        request=(;events=[prev.event,event],groups=[prev.group,group],dependencies,
            at=2plan.sequence+1,rows=[collect(old),collect(new)],target=[old[1],actual],
            members,purpose=:terminal,ports=Int[],parent=nothing,failure=nothing)
        push!(receipt.conflicts,(;members,request.events,request.purpose))
        revision_attempt!(knowledge,history,receipt,request,frame)
    end
end

function settle_generated_methods!(knowledge,plan,frame,after,event,group;
        boundary=:continuous,generated_reads=nothing,generated_route=nothing,frames=(after,),decision_record=nothing,capability=nothing)
    history=revision_history(knowledge,plan.version)
    reviewed=plan.version===8 && FibrePolicy.enabled(decision_record)
    if plan.version===8
        haskey(plan.fibre,:policy)==reviewed || error("Missing or unsolicited fibre selection")
    end
    history.sequence<plan.sequence || error("Duplicate revision settlement")
    response_digest(Base.structdiff(plan,(;plan.seal)))==plan.seal ||
        error("Changed revision request")
    requests,profile=revision_clients(decision_record,plan.before,plan.command,frame)
    (isempty(requests) ? !haskey(plan,:clients) : plan.clients==client_signature(requests,profile)) &&
        last(frames)==after || error("Changed method callers")
    mark_cognitive_write!(:knowledge)
    prev=history.previous
    invalid=knowledge.dependencies.invalid
    independent=!isnothing(group) && !isempty(group) && group ∉ invalid
    eligible=boundary===:continuous &&
        size(frame)==size(after) && first(plan.command) ∉ (0,7) && event ∉ invalid
    continuous=eligible && !isnothing(prev) && prev.event==plan.before && prev.size==size(frame) &&
        history.sequence+1==plan.sequence && prev.event ∉ invalid
    if plan.version===8
        voters=Dict{String,NamedTuple}(c.id=>history.active[c.id]
            for c in Iterators.flatten((plan.calls,plan.challenges)))
        withdrawn=intersect(Set(keys(voters)),invalid)
        prior=isnothing(decision_record) ? nothing : get(decision_record,"generated_methods",nothing)
        if !isnothing(prior)
            prior==plan || error("Changed dispatch after the independent method check")
        elseif plan.before ∉ invalid && isdisjoint(plan.reads,invalid) &&
                all(id->id ∉ invalid,keys(history.active))
            check_method_coverage(history,plan,frame,requests,profile,invalid)
        end
    end
    receipt=(;plan.version,event,group,plan.seal,conflicts=NamedTuple[],repairs=NamedTuple[],
        publications=NamedTuple[],uses=NamedTuple[],withdrawn=NamedTuple[],plan.unknown)
    if plan.version>=5
        receipt=merge(receipt,(;challenges=NamedTuple[]))
    end
    if plan.version>=2
        receipt=merge(receipt,(;obstructions=NamedTuple[],reopened=NamedTuple[]))
        expected=continuous ? revision_wakes(history,invalid,requests,profile) : NamedTuple[]
        live=isempty(invalid) ? plan.wakes : filter(w->w.id ∉ invalid,plan.wakes)
        continuous && expected!=live && error("Changed deferred computation")
    end
    answers=eligible ? client_measurements(requests,frames,event,plan.command,generated_reads,generated_route,profile,capability) :
        Dict{Tuple,Int}()
    if plan.version>=6
        issued=isnothing(decision_record) ? nothing : get(decision_record,"capability",nothing)
        view=continuous ? visible_count_view(frame,plan.command,prev.command,profile,issued) : nothing
        if plan.version>=7
            ordered_before=Dict{String,NamedTuple}(c.id=>history.active[c.id]
                for c in Iterators.flatten((plan.calls,plan.challenges))
                if c.purpose===:aggregate && !isnothing(c.method) && haskey(history.active,c.id))
            if continuous && all(c->c.id ∉ invalid,Iterators.flatten((plan.ordered.probes,plan.ordered.choices)))
                order_propose(history.ordered,view,plan,invalid)==plan.ordered || error("Changed order projection")
            end
        end
        visible=settle_visible!(knowledge.dependencies,history.visible_maps,plan,view,event,group,answers,continuous)
        receipt=merge(receipt,(;visible))
    end
    if plan.version===8
        fibre=settle_fibres!(knowledge.dependencies,history,plan,frame,after,event,group,
            requests,profile,answers,continuous && independent)
        receipt=merge(receipt,(;fibre))
    end
    settle_revision_calls!(knowledge,history,receipt,plan,frame,after,event,group,continuous && independent,answers,profile)
    plan.version===8 && check_method_returns(voters,plan,receipt,after,continuous && independent,answers,withdrawn)
    if plan.version>=2
        reopen_revisions!(knowledge,history,receipt,plan,frame,continuous,independent)
    end
    for id in sort!(collect(keys(history.active)))
        if !continuous || id in invalid
            item=pop!(history.active,id)
            cause=id in invalid ? :withdrawn : :discontinuity
            push!(receipt.withdrawn,(;id,item.members,closed=true,cause))
            id in invalid || invalidate_dependents!(knowledge.dependencies,(id,))
        end
    end
    previous=nothing
    if eligible
        delta=Dict{Int,Int}()
        for n in 1:length(frame)
            value=revision_at(frame,n)
            value==revision_at(after,n) || (delta[n]=value)
        end
        if continuous && independent && !isnothing(prev.group)
            # A live program whose key was unavailable cannot suppress a new
            # obligation. Keep the old domain but reopen the uncovered one.
            issued=plan.version>=4 ? Set((c.id,n) for c in plan.calls for n in c.members) : nothing
            discover_revision_requests!(knowledge,history,receipt,plan,frame,after,event,group,delta,issued)
            prev.group==group || client_requests!(knowledge,history,receipt,plan,frame,event,group,answers,profile,issued)
        end
        earlier=continuous ? prev.command : nothing
        previous=(;event,group=independent ? group : nothing,plan.before,plan.command,size=size(frame),delta,earlier,answers,profile)
        reviewed && (previous=merge(previous,(;policy_anchor=plan.fibre.policy.anchor)))
    end
    if plan.version>=2
        kept=revision_source_ids(history)
        filter!(entry->first(entry) in kept,history.snapshots)
        receipt=merge(receipt,(;pending=length(history.gaps)))
    end
    if plan.version>=7
        ordered=settle_orders!(knowledge,history,ordered_before,plan,receipt,continuous)
        receipt=merge(receipt,(;ordered))
    end
    knowledge.constructions.method_tasks[REVISION_HISTORY]=merge(history,(;previous,plan.sequence))
    receipt
end

function verify_revision_history(k,history)
    index=k.dependencies
    h=history.previous
    revision_version(history)>=2 && verify_revision_gaps(k,history)
    revision_version(history)>=6 && verify_visible_maps(k,history)
    revision_version(history)>=7 && verify_orders(k,history.ordered,2history.sequence+1)
    revision_version(history)===8 && verify_fibres(k.dependencies,history.fibre,2history.sequence+1)
    isnothing(h) && !isempty(history.active) && error("Readers outlived their domain")
    allunique(t.order for t in values(history.active)) || error("Repeated revision order")
    programs=repair_programs()
    for (id,t) in history.active
        scope=revision_scope(t,t.initial,t.ports)
        program=term_shape(t.new)
        expected="revision-reader/"*response_digest((;scope,t.method,t.events,t.invocation,program))
        entry=get(index.owners,id,nothing)
        roots=sort!(unique(String[t.events;t.groups;t.dependencies]))
        sources=isnothing(t.invocation) ? roots : sort!(unique([roots;t.invocation]))
        revision_edges(index,id,entry,sources) && id==expected==t.id && !isempty(t.members) &&
            issorted(t.members) && allunique(t.members) && issubset(t.members,t.initial) &&
            all(i->1<=i<=(t.purpose===:aggregate ? t.binding[2] : prod(h.size)),t.initial) && t.scope==scope &&
            entry.origin==(;kind=:revision_reader,scope,t.method,t.invocation,t.order) &&
            0<t.at==first(t.order)<=2history.sequence+1 && last(t.order)>0 && t.functor==method_functor(t.new,length(first(t.rows))) ||
            error("Corrupt revision reader")
        revision_version(history)>=4 && !isnothing(t.failure) && !valid_repair(t,programs) && error("Lost correction premise")
        if t.origin===:generated
            method=get(k.constructions.method_tasks,t.method,nothing)
            call=get(index.owners,t.invocation,nothing)
            isnothing(method) && error("Missing revision method")
            rule=first(method.proofs).rule
            haskey(t,:search)==haskey(rule.body,:discovery) || error("Lost binding program")
            query=haskey(t,:search) ? restored_port_question(history,t,rule) :
                (;old=term_shape(t.old),t.ports,width=length(first(t.rows)))
            !isnothing(method) && !isnothing(call) && method.definition==t.definition &&
                method.article.body.version==t.generation==call.origin.body.version &&
                method.parent==t.parent && call.origin.kind===:knowledge_use &&
                call.origin.body.argument==response_digest(query) && call.origin.body.purpose===:computation &&
                revision_edges(index,t.invocation,call,sort!(unique([roots;t.method]))) &&
                call.origin.body.reads==call.reads &&
                call.origin.body.source==t.method && call.origin.body.reader==scope &&
                call.origin.body.at==t.at && call.origin.body.answer==response_digest(program) &&
                "knowledge-use/"*response_digest(call.origin.body)==t.invocation ||
                error("Lost method invocation")
            proof=historical_revision_proof(k.constructions.method_tasks,method,t.teaching,t.at)
            !isnothing(proof) && isdisjoint(roots,t.teaching) || error("Lost revision support")
            examples=(proof.a,proof.b)
            t.unseen==all(x->x.ports!=t.ports,examples) &&
                t.new_role==all(x->get(x,:purpose,nothing)!=t.purpose,examples) &&
                t.cross_purpose==(t.new_role && get(proof.a,:purpose,nothing)!=get(proof.b,:purpose,nothing)) ||
                error("Altered method transfer")
        else
            isnothing(t.method) && isnothing(t.invocation) && isnothing(t.definition) &&
                t.origin===(isnothing(t.parent) ? :literal : :correction) && t.generation==0 &&
                isempty(t.teaching) && !t.unseen && !t.new_role && !t.cross_purpose && program==term_shape(revision_term(t.old,t.ports)) || error("Unattributed emission")
        end
    end
    for pending in values(history.waiting),r in pending
        r.settled<=2history.sequence+1 && revision_verdict(r)===:observed ||
            error("Unsettled evidence entered the method queue")
    end
    true
end

# The two adjoining transitions have the same pre-colour at a position iff
# the older transition left it fixed. A sparse inverse delta suffices for
# obtaining every potential distinguishing read of that transition.
const REVISION_HISTORY="revision-history"
const REVISION_OFFSETS=((-1,0),(0,-1),(1,0),(0,1))
const REVISION_WIDTH=3+length(REVISION_OFFSETS)
revision_command(c)=(c[1]*65+c[2]+1)*65+c[3]+1
revision_point(n,w)=divrem(n-1,w).+(1,1)
revision_at(frame,n)=Int(frame[revision_point(n,size(frame,2))...])

function revision_observation(frame,n,command,earlier;delta=nothing,ports=1:REVISION_WIDTH-1,observed=nothing)
    h,w=size(frame)
    row,col=revision_point(n,w)
    at(p)=isnothing(delta) ? revision_at(frame,p) : get(delta,p,revision_at(frame,p))
    values=fill(-1,REVISION_WIDTH)
    values[1]=isnothing(observed) ? at(n) : observed
    for i in ports
        if i==1
            values[2]=revision_command(command)
        elseif i==REVISION_WIDTH-1
            isnothing(earlier) || (values[i+1]=revision_command(earlier))
        elseif i<REVISION_WIDTH
            dr,dc=REVISION_OFFSETS[i-1]
            1<=row+dr<=h && 1<=col+dc<=w && (values[i+1]=at(n+dr*w+dc))
        end
    end
    values
end

function revision_history(knowledge,version=nothing)
    prior=get(knowledge.constructions.method_tasks,REVISION_HISTORY,nothing)
    if !isnothing(prior)
        isnothing(version) || revision_version(prior)===version || error("Changed revision protocol")
        return prior
    end
    history=(;kind=:revision_history,previous=nothing,active=Dict{String,NamedTuple}(),
        waiting=Dict{String,Vector{NamedTuple}}(),sequence=0)
    version===1 && return history
    v2=(;history...,gaps=Dict{String,NamedTuple}(),snapshots=Dict{String,NamedTuple}())
    version===2 && return v2
    v3=(;v2...,learn_bindings=true)
    version===3 && return v3
    v4=(;v3...,repair_all=true)
    (version===4 || isnothing(version)) && return v4
    v5=(;v4...,screen_totals=true)
    version===5 && return v5
    v6=(;v5...,visible_maps=visible_store())
    version===6 && return v6
    v7=(;v6...,ordered=order_store())
    version===7 && return v7
    version===8 || error("Unsupported revision protocol")
    (;v7...,fibre=fibre_store())
end

# A request is frozen for one issuance only. Filter before sorting, and
# keep dictionary order among equal chronological keys. The independent
# coverage check and the later payment each reconstruct their own order.
function revision_scan(history,invalid,requests,profile)
    active=Tuple{String,NamedTuple}[]
    chronology=NTuple{2,Int}[]
    for (id,t) in history.active
        id in invalid && continue
        if t.purpose!==:terminal
            demand=get(requests,(t.purpose,first(first(t.rows))),nothing)
            isnothing(demand) && continue
            t.purpose===:aggregate && (isnothing(profile) || t.binding!=profile.binding) && continue
            any(n->insorted(n,demand),t.members) || continue
        end
        push!(active,(id,t))
        push!(chronology,t.order)
    end
    issorted(chronology) ? active : active[sortperm(chronology)]
end

# No answer field in a request. Only assigned slots are evaluated. An
# unmatched key is an explicit gap, never a prediction of the old colour.
function revision_calls(history,frame,command,invalid,requests,profile,
                        active=revision_scan(history,invalid,requests,profile))
    calls=NamedTuple[]
    unknown=0
    reads=String[]
    token=revision_command(command)
    unique_answers=revision_version(history)>=4
    occupied=Set{Tuple{Symbol,Int,Int}}()
    skipped=0
    # Evidence names never break ties. Several members can validate an
    # edit together, and chronology decides which one first witnesses it.
    for (id,item) in active
        f=item.functor
        # Read a command or old-value guard only if the compiled key
        # actually contains that operand. A rejected member counts once
        # as unavailable, but never starts a sensor or term evaluation.
        terminal=item.purpose===:terminal
        head=item.rows[1][1]
        if 1 in item.ports && !any(r->r[2]==token,item.rows) &&
                any(t->t.name===:input && t.slot==1,f.nodes)
            if unique_answers
                for n in item.members
                    terminal || client_available(requests,item,n,profile) || continue
                    if (item.purpose,head,n) in occupied
                        skipped+=1
                    else
                        unknown+=1
                    end
                end
            else
                unknown+=terminal ? length(item.members) :
                    count(n->client_available(requests,item,n,profile),item.members)
            end
            continue
        end
        guard=terminal && all(r->r[1]==head,item.rows) && any(t->t.name===:input && t.slot==0,f.nodes)
        selected=[1;item.ports .+ 1]
        groups=Dict{Tuple,Vector{Int}}()
        for n in item.members
            terminal || client_available(requests,item,n,profile) || continue
            if unique_answers && (item.purpose,head,n) in occupied
                skipped+=1
                continue
            end
            observed=guard ? revision_at(frame,n) : nothing
            if guard && observed!=head
                unknown+=1
                continue
            end
            values=revision_inputs(frame,n,command,history.previous.command,item,profile;ports=item.ports,observed)
            inputs=values[selected]
            if -1 in inputs
                unknown+=1
                continue
            end
            push!(get!(Vector{Int},groups,Tuple(inputs)),n)
        end
        isempty(groups) && continue
        keys_seen=Dict{Any,Int}()
        for (row,y) in zip(item.rows,item.target)
            key=revision_key(f,row)
            get!(keys_seen,key,y)==y || error("Contradictory revision program")
        end
        for key in sort!(collect(keys(groups)))
            members=groups[key]
            values=fill(-1,f.width)
            values[selected].=key
            expected=get(keys_seen,revision_key(f,values),nothing)
            if isnothing(expected)
                unknown+=length(members)
                continue
            end
            push!(calls,(;id,item.method,item.generation,item.purpose,inputs=collect(key),expected,members))
            unique_answers && foreach(n->push!(occupied,(item.purpose,head,n)),members)
            append!(reads,item.events)
        end
    end
    result=(;calls,unknown,reads=sort!(unique!(reads)))
    unique_answers ? merge(result,(;skipped)) : result
end

function freeze_generated_methods(knowledge,frame,before,command,sequence;decision_record=nothing,version=nothing)
    requests,profile=revision_clients(decision_record,before,command,frame)
    history=revision_history(knowledge,version)
    version=revision_version(history)
    prev=history.previous
    continuous=!isnothing(prev) && before==prev.event && size(frame)==prev.size &&
        sequence==history.sequence+1 && first(command) ∉ (0,7)
    invalid=knowledge.dependencies.invalid
    ready=continuous && prev.event ∉ invalid
    active=ready ? revision_scan(history,invalid,requests,profile) : nothing
    frozen=ready ? revision_calls(history,frame,command,invalid,requests,profile,active) :
        (;calls=NamedTuple[],unknown=0,reads=String[])
    base=(;version,before,command,sequence,frozen...)
    version>=4 && !haskey(base,:skipped) && (base=merge(base,(;skipped=0)))
    if version>=5
        issued=isnothing(decision_record) ? nothing : get(decision_record,"capability",nothing)
        query(id,n)=revision_inputs(frame,n,command,prev.command,history.active[id],profile)
        base=merge(base,screen_revisions(base.calls,issued,history.active,query))
        if version>=6
            view=continuous && prev.event ∉ invalid ? visible_count_view(frame,command,prev.command,profile,issued) : nothing
            base=merge(base,(;visible=visible_propose(history.visible_maps,view,base,invalid)))
            version>=7 && (base=merge(base,(;ordered=order_propose(history.ordered,view,base,invalid))))
        end
    end
    if version>=2
        wakes=continuous && prev.event ∉ invalid ? revision_wakes(history,invalid,requests,profile) : NamedTuple[]
        for w in wakes
            append!(base.reads,w.events)
        end
        isempty(wakes) || sort!(unique!(base.reads))
        base=merge(base,(;wakes))
    end
    isempty(requests) || (base=merge(base,(;clients=client_signature(requests,profile))))
    if version===8
        fibre=fibre_preview(history,base,frame,requests,profile,invalid,ready;
            active,reviewed=FibrePolicy.enabled(decision_record),evidence=knowledge.dependencies)
        append!(base.reads,fibre.reads)
        sort!(unique!(base.reads))
        base=merge(base,(;fibre))
        check_method_coverage(history,base,frame,requests,profile,invalid)
    end
    (;base...,seal=response_digest(base))
end

function check_method_permission(index,plan,before,command)
    (plan.version===1 && !haskey(plan,:wakes) || plan.version in (2,3,4,5,6,7,8) && haskey(plan,:wakes)) &&
        haskey(plan,:challenges)==(plan.version>=5) && haskey(plan,:visible)==(plan.version>=6) &&
        haskey(plan,:ordered)==(plan.version>=7) &&
        haskey(plan,:fibre)==(plan.version===8) &&
        plan.before==before && plan.command==command &&
        response_digest(Base.structdiff(plan,(;plan.seal)))==plan.seal ||
        error("Revision request changed after issue")
    plan.version>=6 && verify_visible_permission(index,plan)
    plan.version>=7 && check_order_permission(index,plan)
    plan.version===8 && check_fibre_permission(index,plan)
    if plan.version>=2
        all(w->w.id ∉ index.invalid && haskey(index.owners,w.id) &&
            index.owners[w.id].origin.kind===:revision_gap && isdisjoint(w.events,index.invalid),plan.wakes) ||
            error("Withdrawn revision gap")
    end
    all(x->haskey(index.owners,x.id) && x.id ∉ index.invalid &&
            index.owners[x.id].origin.kind===:revision_reader &&
            index.owners[x.id].origin.method==x.method &&
            (isnothing(x.method) || x.method ∉ index.invalid),
        Iterators.flatten((plan.calls,get(plan,:challenges,())))) ||
        error("Withdrawn revision at issue")
    true
end

# Select a visible discriminator on the conflicting rows only. Neither
# output value (nor a test event) is a legal input to the emitted program.
function revision_extension(rows,target,ports)
    missing=Int[i for i in 1:length(first(rows))-1 if i ∉ ports]
    for i in 2:length(rows),j in 1:i-1
        target[i]!=target[j] && rows[i][1]==rows[j][1] &&
            all(p->rows[i][p+1]==rows[j][p+1],ports) || continue
        filter!(missing) do p
            a,b=rows[i][p+1],rows[j][p+1]
            a!=-1 && b!=-1 && a!=b
        end
        isempty(missing) && return nothing
    end
    filter!(p->all(r->r[p+1]!=-1,rows),missing)
    isempty(missing) ? nothing : first(missing)
end

function revision_scope(r,members,ports)
    basis=(;r.at,r.events,r.groups,r.dependencies,r.purpose,members,ports,r.rows,r.target,r.failure,r.parent)
    r.purpose===:aggregate && (basis=merge(basis,(;r.binding)))
    haskey(r,:sensors) && (basis=merge(basis,(;r.sensors)))
    response_digest(basis)
end

# Publish an invocation only if it actually regenerated the requested
# graph and can distinguish the observed conflicting rows. Before the
# first rule is available the concrete repair remains a teaching example.
function revision_attempt!(knowledge,history,receipt,request,frame;selected=nothing)
    (;events,groups,dependencies,at,rows,target,members,purpose,ports,parent,failure)=request
    roots=sort!(unique(String[events;groups;dependencies]))
    index=knowledge.dependencies
    isdisjoint(roots,index.invalid) && allunique(groups) || return
    ids=revision_publications(knowledge)
    binding=nothing
    if receipt.version>=3
        for id in ids
            t=knowledge.constructions.method_tasks[id]
            t.parent==parent || continue
            discovery=get(first(t.proofs).rule.body,:discovery,nothing)
            !isnothing(discovery) && discovery.keep==length(ports) || continue
            candidate=use_revision!(knowledge,id,Slot(0),nothing,nothing,nothing,at,roots;
                                    request,frame,expand=isnothing(selected))
            candidate.status===:generated || continue
            binding=(;id,call=candidate)
            request=candidate.binding.request
            rows=request.rows
            selected=candidate.binding.search.ports
            break
        end
    end
    if isnothing(selected)
        port=revision_extension(rows,target,ports)
        if isnothing(port)
            receipt.version>=2 && deferred_revision!(knowledge,history,receipt,request,frame)
            return
        end
        selected=[ports;port]
    end
    scope=isnothing(binding) ? revision_scope(request,members,selected) : binding.call.binding.scope
    old=Slot(0)
    tasks=knowledge.constructions.method_tasks
    generation=0
    method=definition=invocation=nothing
    origin=isnothing(parent) ? :literal : :correction
    unseen=new_role=cross_purpose=false
    teaching=String[]
    width=length(first(rows))
    generated=nothing
    for id in ids
        !isnothing(binding) && binding.id!=id && continue
        t=tasks[id]
        isnothing(binding) && haskey(first(t.proofs).rule.body,:discovery) && continue
        t.parent==parent || continue
        length(first(t.proofs).a.ports)==length(selected) || continue
        call=isnothing(binding) ? use_revision!(knowledge,id,old,selected,width,scope,at,roots) : binding.call
        call.status===:generated || continue
        proof=revision_proof(tasks,t,index.invalid,roots,at).proof
        teaching=proof.rule.roots
        unseen=all(x->x.ports!=selected,(proof.a,proof.b))
        new_role=all(x->get(x,:purpose,nothing)!=purpose,(proof.a,proof.b))
        cross_purpose=new_role && get(proof.a,:purpose,nothing)!=get(proof.b,:purpose,nothing)
        generation=call.generation
        method=id
        definition=call.definition
        invocation=call.receipt.id
        generated=call
        origin=:generated
        break
    end
    if isnothing(generated)
        term=revision_term(old,selected)
        functor=method_functor(term,width)
    else
        term=generated.term
        functor=generated.functor
    end
    key=Dict{Any,Int}()
    for (row,y) in zip(rows,target)
        get!(key,revision_key(functor,row),y)==y || error("Revision failed its obstruction")
    end
    id="revision-reader/"*response_digest((;scope,method,events,invocation,program=term_shape(term)))
    id in index.invalid && return
    reads=isnothing(invocation) ? roots : [roots;invocation]
    order=(at,1+length(receipt.repairs))
    register_consumer!(index,id,(;kind=:revision_reader,scope,method,invocation,order);reads)
    program=(;request...,id,scope,order,initial=members,ports=selected,origin,method,definition,invocation,
        generation,unseen,new_role,cross_purpose,teaching,old,new=term,functor,checked=false)
    isnothing(binding) || (program=merge(program,(;binding.call.binding.search)))
    history.active[id]=program
    if receipt.version>=4 || (receipt.version>=2 && (!isnothing(method) || haskey(request,:sensors)))
        revision_views!(history,events,frame)
    end
    issued=(;id,scope,method,definition,invocation,generation,purpose,origin,
        events,groups,members,ports=selected,program=term_shape(term),parent,failure,unseen,new_role)
    haskey(request,:sensors) && (issued=merge(issued,(;request.sensors)))
    isnothing(binding) || (issued=merge(issued,(;binding.call.binding.search)))
    push!(receipt.repairs,issued)
    id
end

# An enduring definition and a revocable publication have different keys.
# The same syntax learned again after losing its last proof receives a new
# source identity. No old child or dispatch is revived by that publication.
const REVISION_REQUIREMENTS=(:visible,:separate,:replayed)
const REVISION_INPUTS=(:old_key,:permitted_projections)
const REVISION_OUTPUT=:read_program

function revision_article(rule,parent)
    parents=isnothing(parent) ? String[] : [parent]
    declare_knowledge(:program,"revision/"*rule.claim,rule.generation,rule.through,rule.definition;
        premises=REVISION_REQUIREMENTS,inputs=REVISION_INPUTS,output=REVISION_OUTPUT,parents)
end

# Re-prove the ancestor path too. Its earliest proof may be gone even
# when the declaration still has another independent proof. Use the new
# evidence time; never backdate the replacement into an earlier decision.
function revision_proof(tasks,t,invalid,events,at)
    reason=:withdrawn
    t.article.id in invalid && return (;status=reason)
    for p in t.proofs
        isdisjoint(p.support,invalid) || continue
        if p.rule.through>=at
            reason===:withdrawn && (reason=:chronology)
            continue
        elseif !isdisjoint(p.support,events)
            reason=:overlap
            continue
        end
        isnothing(t.parent) && return (;status=:live,proof=p)
        prior=tasks[t.parent]
        prior.article.body.acquired<t.article.body.acquired || error("Circular revision parent")
        a=revision_proof(tasks,prior,invalid,union(events,p.support),at)
        if a.status!==:live
            reason=a.status
            continue
        end
        r=p.rule
        ref=a.proof.rule
        roots=sort!(union(ref.roots,p.support))
        through=max(ref.through,r.through)
        claim=response_digest((;r.definition,roots,through,r.parent,r.generation))
        rule=merge(r,(;roots,through,claim))
        return (;status=:live,proof=merge(p,(;rule)))
    end
    (;status=reason)
end

function revision_publications(knowledge)
    tasks=knowledge.constructions.method_tasks
    invalid=knowledge.dependencies.invalid
    list=String[id for (id,t) in tasks if t.kind===:revision_method && id ∉ invalid]
    sort!(list;by=id->(tasks[id].article.body.acquired,id))
end

function publish_revision!(knowledge,a,b;parent=nothing)
    index=knowledge.dependencies
    tasks=knowledge.constructions.method_tasks
    support=sort!(union(revision_roots_for(a),revision_roots_for(b)))
    isdisjoint(support,index.invalid) || return (;status=:withdrawn)
    predecessor=nothing
    if !isnothing(parent)
        haskey(tasks,parent) && parent ∉ index.invalid || return (;status=:withdrawn)
        basis=revision_proof(tasks,tasks[parent],index.invalid,support,min(a.at,b.at))
        basis.status===:live || return (;status=basis.status)
        predecessor=basis.proof.rule
    end
    rule=discover_revision_method(a,b;parent=predecessor)
    rule.status===:generated || return (;status=rule.status)
    definition=rule.definition
    definition in index.invalid && return (;status=:withdrawn)
    proof=(;a,b,rule,predecessor,support)
    live=revision_publications(knowledge)
    prior=findfirst(id->tasks[id].definition==definition && tasks[id].parent==parent,live)
    if isnothing(prior)
        article=revision_article(rule,parent)
        article.id in index.invalid && return (;status=:withdrawn)
        id=install_knowledge!(KnowledgeAdmissions(index),article)
        proofs=NamedTuple[proof]
        status=:published
    else
        id=live[prior]
        article=tasks[id].article
        proofs=tasks[id].proofs
        any(p->p.support==support,proofs) && return (;status=:duplicate,id,definition)
        proofs=NamedTuple[proofs;proof]
        status=:reproved
    end
    origin=(;kind=:knowledge_source,article,proof_paths=[p.support for p in proofs])
    register_consumer!(index,id,origin;reads=article.body.parents)
    id ∉ index.invalid || error("Circular revision publication")
    tasks[id]=(;kind=:revision_method,parent,article,definition,proofs)
    issued=(;status,id,definition,parent,rule.generation,support,rule.claim)
    haskey(rule.body,:discovery) ? merge(issued,(;rule.body.discovery)) : issued
end

function use_revision!(knowledge,id,old,ports,width,reader,at,events;effect=:pure,request=nothing,frame=nothing,expand=false)
    tasks=knowledge.constructions.method_tasks
    index=knowledge.dependencies
    effect===:pure || return (;status=:unsafe)
    !isempty(events) && allunique(events) || return (;status=:missing_source)
    haskey(tasks,id) && id ∉ index.invalid && haskey(index.owners,id) &&
        isdisjoint(events,index.invalid) || return (;status=:withdrawn)
    t=tasks[id]
    t.kind===:revision_method && t.article==index.owners[id].origin.article &&
        t.definition ∉ index.invalid || return (;status=:withdrawn)
    basis=revision_proof(tasks,t,index.invalid,events,at)
    basis.status===:live || return (;status=basis.status)
    r=basis.proof.rule
    binding=nothing
    if haskey(r.body,:discovery)
        isnothing(ports) && isnothing(reader) && isnothing(width) && !isnothing(request) &&
            old===Slot(0) && request.ports==retained_ports(request) && request.parent==t.parent &&
            request.at==at || return (;status=:unbound)
        roots=sort!(unique(String[request.events;request.groups;request.dependencies]))
        events==roots && allunique(request.groups) &&
            length(request.events)==length(request.rows)==length(request.groups) || return (;status=:missing_source)
        if isnothing(t.parent)
            isnothing(request.failure) || return (;status=:unbound)
        else
            !isnothing(request.failure) && request.failure.parent==tasks[t.parent].definition &&
                request.failure.program==term_shape(revision_term(old,request.ports)) || return (;status=:unbound)
        end
        binding=discover_arguments(revision_history(knowledge),r.body.discovery,request,frame;expand)
        isnothing(binding) && return (;status=:underdetermined)
        ports=binding.search.ports
        width=length(first(binding.request.rows))
        reader=binding.scope
    end
    generated=materialize_revision(r,old,ports,width;events,withdrawn=index.invalid,at)
    generated.status===:generated || return (;status=generated.status)
    book=KnowledgeAdmissions(index)
    article=t.article
    book.latest[(:program,article.body.locator)]=article
    query=isnothing(binding) ? (;old=term_shape(old),ports,width) : binding.query
    verify(q)=(;visible=body_before(r.body),separate=isdisjoint(r.roots,events),
                replayed=t.definition==revision_definition(r.body) && verify_method_functor(generated.functor))
    call=read_knowledge!(book,article,revision_material(r.body),query;purpose=:computation,reader,at,
            inputs=REVISION_INPUTS,output=REVISION_OUTPUT,verify,reads=events) do _
        term_shape(generated.term)
    end
    call.status===:read || return (;status=call.status)
    (;generated...,call.receipt,claim=r.claim,definition=r.definition,generation=r.generation,binding)
end

body_before(body)=body.phase===:before && body.effect===:pure

# Reconstruct the *actual* support path at the time of a past issue. A
# later proof of the grandparent can make a live parent available on a
# different path. Its new claim need not equal the first stored claim.
# Each recursive step consumes a nonempty disjoint set of original roots.
function historical_revision_proof(tasks,t,roots,at;through=nothing)
    issorted(roots) && allunique(roots) && !isempty(roots) || return nothing
    for p in t.proofs
        r=p.rule
        r.through<at && !isempty(p.support) && issubset(p.support,roots) || continue
        !isnothing(through) && r.through>through && continue
        remaining=setdiff(roots,p.support)
        latest=isnothing(through) || r.through==through ? nothing : through
        if isnothing(t.parent)
            isempty(remaining) && isnothing(latest) && return p
        else
            prior=get(tasks,t.parent,nothing)
            !isnothing(prior) && prior.article.body.acquired<t.article.body.acquired || continue
            limit=isnothing(through) ? at : min(at,through+1)
            witness=historical_revision_proof(tasks,prior,remaining,limit;through=latest)
            isnothing(witness) || return p
        end
    end
    nothing
end

function revision_integrity(r)
    r.status===:generated && r.definition==revision_definition(r.body) &&
        r.claim==response_digest((;r.definition,r.roots,r.through,r.parent,r.generation))
end

function recorded_predecessor(tasks,id,p)
    parent=get(tasks,id,nothing)
    ref=p.predecessor
    !isnothing(parent) && parent.kind===:revision_method && !isnothing(ref) &&
        parent.definition==ref.definition && parent.article.body.version==ref.generation &&
        first(parent.proofs).rule.parent==ref.parent && revision_integrity(ref) || return false
    at=min(p.a.at,p.b.at)
    ref.through<at && !isnothing(historical_revision_proof(tasks,parent,ref.roots,at;through=ref.through))
end

# Check the exact registered premises and their reverse subscriptions.
# An otherwise intact proof cannot be retired reliably if an edge is lost.
function revision_edges(index,id,entry,sources)
    !isnothing(entry) && entry.reads==sources && isempty(entry.proofs) && isempty(entry.watches) &&
        all(source->id in get(index.readers,source,()),sources)
end

# Restore only data. Recompute both original proofs, the parent diagnosis,
# and the emitted syntax. A saved method never authorizes a new observation.
function verify_revision_tasks(knowledge)
    index=knowledge.dependencies
    tasks=knowledge.constructions.method_tasks
    for (id,t) in tasks
        if t.kind===:revision_history
            id==REVISION_HISTORY || error("Foreign revision history")
            verify_revision_history(knowledge,t)
            continue
        end
        t.kind===:revision_method || error("Unknown revision task")
        haskey(index.owners,id) && !isempty(t.proofs) && id==t.article.id &&
            t.article==revision_article(first(t.proofs).rule,t.parent) ||
            error("Missing revision declaration")
        entry=index.owners[id]
        orig=entry.origin
        sources=sort!(union(collect(String,t.article.body.parents),Iterators.flatten(p.support for p in t.proofs)))
        revision_edges(index,id,entry,sources) && orig.kind===:knowledge_source && orig.article==t.article &&
            orig.proof_paths==[p.support for p in t.proofs] &&
            orig.required_reads==collect(t.article.body.parents) || error("Changed revision supports")
        for p in t.proofs
            if isnothing(t.parent)
                isnothing(p.predecessor) || error("Unbound revision ancestor")
            else
                recorded_predecessor(tasks,t.parent,p) || error("Lost revision ancestor")
            end
            r=discover_revision_method(p.a,p.b;parent=p.predecessor)
            r.status===:generated && revision_integrity(p.rule) && r.definition==t.definition==p.rule.definition &&
                t.article.body.version==r.generation && r.claim==p.rule.claim && p.rule.roots==r.roots &&
                p.support==sort!(union(revision_roots_for(p.a),revision_roots_for(p.b))) ||
                error("Unreproducible revision proof")
        end
    end
    true
end

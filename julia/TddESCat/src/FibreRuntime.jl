# Protocol 8 uses only a current obligation for which no earlier reader
# has issued an answer. Reconstruct any ephemeral worker from plain data.
function fibre_bank(index,ledger,root)
    base=fibre_issuer(ledger.sources[root])
    current=Dict{Tuple,NamedTuple}(k=>fibre_issuer(ledger.sources[id]) for (k,id) in ledger.current)
    FibreAuthority.Bank(KnowledgeAdmissions(index),base,current)
end
function fibre_raw(history,t)
    Tuple(fibre_frame(history.snapshots[e].frame) for e in t.events)
end
function fibre_binding(t,raw)
    indices,other=FibreInvention.markings(t.rows,t.target,t.failure.ports,t.events)
    map(indices) do i
        j=i==3 ? first(indices) : 3
        FibreInvention.profile((raw[i],raw[other],raw[j]))
    end
end
function fibre_problem(history,t,raw,image)
    FibreInvention.target(t.rows,t.target,t.failure.ports,t.events,raw,image)
end

# Preview owns its temporary grants and calls. Copy only the verified source
# lineage, including each posted reverse edge. Never infer a grant from a term.
function copy_fibre_proof!(temporary,live,id,at)
    temporary===live && throw(ArgumentError("Preview requires a private index"))
    todo=Tuple{String,Int}[(id,at)]
    while !isempty(todo)
        ref,limit=pop!(todo)
        haskey(temporary.owners,ref) && continue
        node=knowledge_registration(live,ref,limit,nothing)
        isnothing(node) && error("Missing or unregistered fibre source")
        entry=live.owners[ref]
        temporary.owners[ref]=entry
        post_reads!(temporary,ref,entry.reads)
        for parent in node.parents
            knowledge_reference(parent) && push!(todo,(parent,node.time))
        end
    end
    temporary
end

# When the grant is first proposed we use a private index. The actual
# ledger receives the same grant and call at settlement, if still live.
function fibre_preview(history,plan,frame,requests,profile,invalid,continuous;
                       index=nothing,issued=Dict{String,NamedTuple}(),reviewed=false,evidence=nothing,
                       active=nothing)
    ledger=history.fibre
    source=fibre_root(ledger,invalid)
    calls=NamedTuple[]
    probes=NamedTuple[]
    reads=String[]
    skipped=0
    unserved=0
    eligible=0
    occupied=Set((c.purpose,c.inputs[1],n) for c in Iterators.flatten((plan.calls,plan.challenges))
        if c.purpose!==:terminal for n in c.members)
    terminal=Set(n for c in plan.calls if c.purpose===:terminal for n in c.members)
    selected=Set{Tuple{Symbol,Int,Int}}()
    bank=nothing
    preview=isnothing(index)
    image=nothing
    programs=repair_programs()
    if continuous && isnothing(active)
        active=revision_scan(history,invalid,requests,profile)
    end
    for (id,t) in (continuous ? active : ())
        id==t.id || error("Mismatched revision identity")
        fibre_candidate(t,programs) || continue
        needed=Int[]
        head=t.rows[1][1]
        for n in t.members
            client_available(requests,t,n,profile) || continue
            d=(t.purpose,head,n)
            if t.purpose===:terminal
                (head!=revision_at(frame,n) || n in terminal) && continue
            elseif d in occupied
                continue
            end
            eligible+=1
            if d in selected
                skipped+=1
                continue
            end
            if isnothing(source)
                v=get(ledger.verified,(t.id,n),nothing)
                if isnothing(v) || v.sequence>=plan.sequence || v.event in invalid
                    unserved+=1
                    continue
                end
                probe=client_input(frame,n,plan.command,history.previous.command,t.purpose,head;profile)
                length(probe)<=length(first(t.rows)) || error("Invalid probe width")
                rows=[r[1:length(probe)] for r in t.rows]
                if probe in rows || only(t.failure.ports)>=length(probe)
                    unserved+=1
                    continue
                end
                push!(probes,(;t.id,t.purpose,member=n,probe,rows,verified=v.event))
                append!(reads,[t.events;v.event])
            elseif t.purpose in (:reuse,:protection)
                # Only these clients expose a two-valued endpoint. The
                # generator's slots have no type-specific sensor or label.
                push!(needed,n)
            else
                unserved+=1
                continue
            end
            push!(selected,d)
        end
        isempty(needed) && continue
        if !isdisjoint(ledger.sources[source].roots,t.events)
            unserved+=length(needed)
            continue
        end
        raw=fibre_raw(history,t)
        history_shapes=fibre_binding(t,raw)
        scope=minimum(history_shapes)
        sid=get(ledger.current,scope,source)
        if sid in invalid
            unserved+=length(needed)
            continue
        end
        if isnothing(bank)
            if isnothing(index)
                index=DependencyIndex()
                union!(index.invalid,invalid)
            end
            bank=fibre_bank(index,ledger,source)
        end
        if preview
            isnothing(evidence) && error("Missing reader source index")
            copy_fibre_proof!(index,evidence,sid,2plan.sequence)
        end
        reader=response_digest((;t.id,needed,plan.sequence))
        g=FibreAuthority.compile!(bank,history_shapes,t.events,reader,2plan.sequence;clients=[t.id])
        g.status===:read || error("Unlicensed reader")
        isnothing(image) && (image=fibre_frame(frame))
        observation=fibre_problem(history,t,raw,image)
        append!(reads,t.events)
        claims=FibreAuthority.read_many!(bank,g,observation,plan.before,2plan.sequence,string.(needed))
        for (n,claim) in zip(needed,claims)
            issued[claim.call]=(;g,observation)
            push!(calls,(;t.id,t.purpose,head,member=n,scope,source=sid,generation=g.receipt.version,
                grant=g.receipt.id,programs=g.value.programs,claim...))
        end
    end
    !isnothing(bank) && (issued["bank"]=(;bank))
    p=(;source,eligible,skipped,unserved,reads=sort!(unique!(reads)),probes,calls)
    reviewed ? FibrePolicy.attach(history,plan,p,invalid) : p
end

function check_fibre_permission(index,plan)
    p=plan.fibre
    haskey(p,:policy) && FibrePolicy.permission(index,p)
    ids=unique([c.source for c in p.calls])
    isnothing(p.source) || push!(ids,p.source)
    all(id->id ∉ index.invalid && haskey(index.owners,id) &&
        index.owners[id].origin.kind===:knowledge_source,ids) &&
        isdisjoint(p.reads,index.invalid) && issubset(p.reads,plan.reads) &&
        all(c->c.id ∉ index.invalid && haskey(index.owners,c.id) &&
            index.owners[c.id].origin.kind===:revision_reader,Iterators.flatten((p.probes,p.calls))) &&
        allunique(c.call for c in p.calls) &&
        p.eligible==p.skipped+p.unserved+length(p.probes)+length(p.calls) ||
        error("Withdrawn or duplicated fibre grant")
    true
end

function fibre_payment(line,issued,actual)
    h=issued[line.call]
    first,second=h.observation
    (;line.call,line.grant,expect=line.answer,actual,frames=first[1].frames,
        labels=(first[2],second[2]),events=h.g.events)
end
function fibre_reconstruct(x)
    a,b,c,q=x.frames
    ((FibreInvention.Graph((a,b,c,q)),x.labels[1]),(FibreInvention.Graph((c,b,a,q)),x.labels[2]))
end
function fibre_evidence!(sample,support,batch)
    (;event,before)=batch
    push!(support,event,before)
    seen=Set{Tuple{String,Int}}()
    for x in batch.paid
        if (x.grant,x.actual) ∉ seen
            append!(sample,FibreInvention.facts(fibre_reconstruct(x),x.actual))
            push!(seen,(x.grant,x.actual))
        end
        union!(support,x.events)
        push!(support,"observed/"*response_digest((;x.call,x.actual,event)))
    end
end
function fibre_seed(ledger,root)
    vcat((FibreInvention.facts(fibre_lesson(t).probe,t.actual) for t in ledger.proofs[root])...)
end
function fibre_refine!(ledger,bank,scope,issued,batch)
    root=bank.base.article.id
    prior=get!(Vector{NamedTuple},ledger.batches,(root,scope))
    groups=get!(Vector{String},ledger.granted,scope)
    if !any(x->x.expect!=x.actual,batch.paid)
        push!(prior,merge(batch,(;child=nothing)))
        return nothing
    end
    support=Set{String}()
    sample=fibre_seed(ledger,root)
    for record in prior
        fibre_evidence!(sample,support,record)
    end
    bank.samples[scope]=sample
    bank.evidence[scope]=support
    records=[(;x.expect,x.actual,batch.event,group=batch.event,x.call,problem=issued[x.call].observation)
        for x in batch.paid]
    history=issued[first(records).call].g.history
    parent=FibreAuthority.issuer(bank,scope).article.id
    p=FibreAuthority.revise!(bank,history,records,batch.at)
    id=p.article.id
    invalidate_dependents!(bank.book.index,unique(groups))
    retired=sort!(unique(groups))
    empty!(groups)
    ledger.sources[id]=fibre_data(p)
    ledger.current[scope]=id
    push!(prior,merge(batch,(;child=id)))
    (;id,parent,scope,retired,p.body.generation,p.body.term,p.body.changes)
end

function settle_fibres!(index,history,plan,frame,after,event,group,requests,profile,answers,eligible)
    ledger=history.fibre
    p=plan.fibre
    uses=NamedTuple[]
    revisions=NamedTuple[]
    issued=Dict{String,NamedTuple}()
    publication=nothing
    intact=fibre_root(ledger,index.invalid)==p.source &&
        isdisjoint(p.reads,index.invalid) &&
        all(c->c.id ∉ index.invalid && c.source ∉ index.invalid,p.calls) &&
        all(q->q.id ∉ index.invalid,p.probes)
    available=intact && eligible && event==group
    reviewed=haskey(p,:policy)
    if reviewed
        FibrePolicy.propose(history,plan,p,index.invalid)==p.policy || !intact ||
            error("Changed policy or frozen evidence")
    end
    if intact && (!isempty(p.calls) || !isempty(p.probes))
        preview=fibre_preview(history,plan,frame,requests,profile,index.invalid,true;index,issued,reviewed)
        preview==p || error("Changed instruction or input after issue")
        for (scope,grant) in unique((c.scope,c.grant) for c in p.calls)
            push!(get!(Vector{String},ledger.granted,scope),grant)
        end
        if available && !isempty(p.probes)
            publication=fibre_teach!(index,history,plan,p.probes,frame,after,answers,event)
        end
    end
    paid=Dict{Tuple,Vector{NamedTuple}}()
    for line in p.calls
        t=history.active[line.id]
        actual=available && !isnothing(line.answer) && event ∉ t.events && group ∉ t.groups ?
            get(answers,(line.purpose,line.head,line.member),nothing) : nothing
        status=isnothing(line.answer) ? :open : isnothing(actual) ? :unknown :
            line.answer==actual ? :supported : :refuted
        push!(uses,(;line.call,line.source,line.generation,line.member,line.answer,actual,status))
        isnothing(actual) && continue
        row=fibre_payment(line,issued,actual)
        reviewed && (row=merge(row,(;purpose=FibrePolicy.role(line))))
        push!(get!(Vector{NamedTuple},paid,line.scope),row)
    end
    retired=Dict{Tuple,Vector{String}}()
    for scope in sort!(collect(keys(paid)))
        batch=(;event,plan.before,at=2plan.sequence+1,paid=paid[scope])
        if reviewed
            source=get(ledger.current,scope,p.source)
            batch=FibrePolicy.observe!(index,batch,scope,p.policy.anchor,plan.command,source)
        end
        any(x->x.expect!=x.actual,batch.paid) && (retired[scope]=sort!(unique(ledger.granted[scope])))
        change=fibre_refine!(ledger,issued["bank"].bank,scope,issued,batch)
        isnothing(change) || push!(revisions,change)
    end
    receipt=(;uses,revisions,publication)
    reviewed && (receipt=merge(receipt,(;policy=FibrePolicy.settle(p,uses,available))))
    check_fibre_returns(index,history,plan,receipt,event,group,answers,available,retired)
    receipt
end

function verify_fibres(index,ledger,at)
    for t in ledger.pool
        2t.through<at || error("Unissued teaching row")
        fibre_lesson(t)
    end
    for id in ledger.roots
        lessons=ledger.proofs[id]
        item=ledger.sources[id]
        teachers=fibre_teacher.(lessons)
        learned=FibreInvention.induce(teachers)
        item.body.generation==1 && item.body.term==FibreInvention.syntax(learned.root) &&
            all(t->2t.through<item.article.body.acquired<=at,lessons) &&
            item.roots==sort!(union(teachers[1].roots,teachers[2].roots)) ||
            error("Changed induction evidence")
    end
    known=copy(ledger.roots)
    expected=Dict{Tuple,String}()
    for ((root,scope),batches) in ledger.batches
        parent=root
        observations=fibre_seed(ledger,root)
        support=Set{String}()
        through=ledger.sources[root].article.body.acquired
        for rec in batches
            through<rec.at<=at && rec.event ∉ support || error("Repeated or future payment")
            all(x->haskey(x,:purpose)==haskey(rec,:review),rec.paid) ||
                error("Missing method comparison evidence")
            haskey(rec,:review) && FibrePolicy.verify(index,rec,scope,parent)
            p=fibre_issuer(ledger.sources[parent])
            for x in rec.paid
                problem=fibre_reconstruct(x)
                origin=index.owners[x.call].origin.content
                FibreInvention.scope(problem)==scope && x.expect==FibreInvention.invoke(p.program,problem).value &&
                    origin.answer==x.expect && origin.key==x.grant && origin.at+1==rec.at && origin.before==rec.before &&
                    origin.digest==response_digest(FibreAuthority.fingerprint(problem)) &&
                    x.call=="fibre-call/"*response_digest(origin) || error("Lost reader payment")
            end
            fibre_evidence!(observations,support,rec)
            failed=any(x->x.actual!=x.expect,rec.paid)
            failed==!isnothing(rec.child) || error("Uncredited or unfounded correction")
            if failed
                child=ledger.sources[rec.child]
                child.article.body.parents==(parent,) && child.article.body.acquired==rec.at &&
                    child.body.generation==p.body.generation+1 && child.body.scope==scope &&
                    child.roots==sort!(collect(support)) &&
                    child.body.term==FibreInvention.syntax(FibreInvention.solve(observations,p.program)) ||
                    error("Unsupported method change")
                parent=rec.child
                push!(known,parent)
                root==last(ledger.roots) && (expected[scope]=parent)
            end
            through=rec.at
        end
    end
    Set(known)==Set(keys(ledger.sources)) && expected==ledger.current || error("Unbacked method")
    for (id,p) in ledger.sources
        article=p.article
        owner=index.owners[id]
        deps=collect(String,article.body.parents)
        roots=sort!(union(deps,p.roots))
        id==article.id && article.body.definition==response_digest(p.body) &&
            owner.origin.kind===:knowledge_source && owner.origin.article==article &&
            owner.origin.proof_paths==[p.roots] && revision_edges(index,id,owner,roots) ||
            error("Lost instruction declaration")
    end
    true
end

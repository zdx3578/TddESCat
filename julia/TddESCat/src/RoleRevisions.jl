# Compare the consumption of a foreign projection with a reader that has
# access only to observations in this uninterrupted local sequence.
const RevisionAddress=Tuple{Int,String,Pixel,Int,Int,Int}
const ROLE_REVISION=(;version=1,minimum_families=2,previous=:retained,
    source_sha256=bytes2hex(sha256(read(joinpath(@__DIR__,"RoleRevisions.jl")))))

function revision_study(library)
    upstream=transition_study(library)
    program=knowledge_source(:program,"TddESCat/RoleRevisions.jl#revision_trial!",1,0,ROLE_REVISION;
        inputs=(:transition,:local_observations),output=:role_comparison,premises=(:frozen,:bound))
    install_knowledge!(upstream.book,program)
    return (;upstream,program,history=Dict{RevisionAddress,Vector{NamedTuple}}(),
        pending=Dict{String,String}(),payments=Dict{String,NamedTuple}())
end

revision_address(packet,b)=(packet.action["id"],b.key,b.site,b.columns[1],b.columns[2],b.columns[4])

# A witness is needed for every distinct outcome, not for every occurrence.
# Keep alternatives in the ledger so that withdrawal of a first witness
# can reveal the next independent witness of that same outcome.
function revision_witnesses(study,packet,b)
    rows=NamedTuple[]
    b.columns[5]==1 && !isempty(packet.parents) || return rows
    invalid=study.upstream.book.index.invalid
    for r in get(study.history,revision_address(packet,b),())
        (r.event in invalid || r.root in invalid || any(q->q.value==r.value,rows)) && continue
        push!(rows,r)
        length(rows)==length(REBINDING_OUTCOMES) && break
    end
    return rows
end

function revision_families(lib,domain,columns,proof)
    proof.value!=:retained && isempty(proof.removed) && columns[5]==1 ||
        error("Inapplicable transition correction")
    matches=intersect(domain.domain,get(lib.postings,(5,1),BitSet()))
    for i in 1:6
        isodd(proof.mask>>(i-1)) || continue
        intersect!(matches,get(lib.postings,(i,columns[i]),BitSet()))
        length(matches)<2 && break
    end
    length(matches)>=2 || return nothing
    issubset(matches,lib.labels[proof.value]) || error("Conflicting external change")
    families=sort!(unique([order_game(lib.rows[i].game) for i in matches]))
    length(families)>=ROLE_REVISION.minimum_families || return nothing
    return (;proof.mask,families,rows=length(matches),evidence=semantic_hash(collect(matches)))
end

function revision_answers(lib,domain,b,witnesses,vote)
    index=b.columns[5]
    recent=iszero(index) ? nothing : REBINDING_OUTCOMES[index]
    prior=isnothing(vote) || isnothing(vote.expected) ? recent : vote.expected
    if recent!=:retained
        status=isnothing(recent) ? :no_history : :recent_change
        return (;recent,prior,local_only=recent,combined=recent,status,correction=nothing)
    end
    if !isempty(witnesses)
        unanimous=length(witnesses)==1
        value=unanimous ? only(witnesses).value : recent
        status=!unanimous ? :local_conflict : value==recent ? :local_agreement : :local_change
        return (;recent,prior,local_only=value,combined=value,status,correction=nothing)
    end
    if prior==recent
        status=isnothing(vote) || isnothing(vote.expected) ? :no_projection : :agreement
        return (;recent,prior,local_only=recent,combined=recent,status,correction=nothing)
    end
    for proof in vote.proofs
        isempty(proof.removed) && proof.value==prior || continue
        correction=revision_families(lib,domain,b.columns,proof)
        isnothing(correction) && continue
        return (;recent,prior,local_only=recent,combined=prior,status=:external_change,correction)
    end
    return (;recent,prior,local_only=recent,combined=recent,status=:unsupported_binding,correction=nothing)
end

function revision_trial!(study,state,packet)
    (;upstream,program)=study
    raw=transition_trial!(upstream,state,packet)
    witnesses=[revision_witnesses(study,packet,b) for b in packet.binding]
    reads=String[packet.before;packet.parents;packet.ancestry]
    if !isnothing(raw.votes)
        push!(reads,raw.call.receipt.id)
    end
    for rows in witnesses,r in rows
        push!(reads,r.root,r.event)
    end
    query=(;transition=response_digest(raw),witnesses)
    now=length(study.payments)+1
    result=Ref{Any}(nothing)
    verify(x)=(;frozen=get(upstream.pending,packet.root,nothing)==x.transition,
        bound=packet.game==upstream.library.target && length(packet.binding)==length(x.witnesses))
    call=read_knowledge!(upstream.book,program,ROLE_REVISION,query;purpose=:computation,reader="role_revision",at=now,
        inputs=(:transition,:local_observations),output=:role_comparison,reads,verify) do x
        domain=isnothing(raw.votes) ? nothing : transition_domain(upstream.library,packet)
        result[]=[revision_answers(upstream.library,domain,b,x.witnesses[i],
            isnothing(raw.votes) ? nothing : raw.votes[i]) for (i,b) in enumerate(packet.binding)]
        return response_digest(result[])
    end
    offer=(;raw,witnesses,call,answers=call.status==:read ? result[] : nothing)
    stamp=response_digest(offer)
    get!(study.pending,packet.root,stamp)==stamp || error("Changed comparison before payment")
    return offer
end

function revision_paid!(study,state,offer,receipt)
    packet=offer.raw.packet
    stamp=response_digest(offer)
    old=get(study.payments,packet.root,nothing)
    if !isnothing(old)
        stamp==old.stamp && receipt==old.feedback.paid.receipt || error("Changed paid comparison")
        return deepcopy(old.feedback)
    end
    get(study.pending,packet.root,nothing)==stamp || error("Unissued comparison")
    paid=transition_paid!(study.upstream,state,offer.raw,receipt)
    invalid=study.upstream.book.index.invalid
    live=offer.call.status==:read && offer.call.receipt.id ∉ invalid
    # Break history at a missing predecessor, reset, level change or alias.
    readable=paid.bound && all(!isnothing,receipt.values)
    (!readable || isempty(packet.parents)) && empty!(study.history)
    if readable
        for (b,value) in zip(packet.binding,receipt.values)
            row=(;receipt.event,packet.root,value)
            push!(get!(Vector{NamedTuple},study.history,revision_address(packet,b)),row)
        end
    end
    feedback=(;paid,live,readable)
    study.payments[packet.root]=(;stamp,feedback=deepcopy(feedback))
    delete!(study.pending,packet.root)
    return feedback
end

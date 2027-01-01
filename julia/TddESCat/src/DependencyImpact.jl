# Only a downstream use, not a declared graph edge, can establish that a
# source mattered. Reuse the production withdrawal operator in read-only
# mode. This neither clones a full index nor calls the consumer again.
function dependency_impact(index::DependencyIndex, targets, removed)
    asked=sort!(unique(String[x for x in targets]))
    cut=sort!(unique(String[x for x in removed]))
    !isempty(asked) && !isempty(cut) && all(x->!isempty(x),asked) && all(x->!isempty(x),cut) ||
        throw(ArgumentError("Missing dependency experiment"))
    isdisjoint(asked,cut) || throw(ArgumentError("A removed consumer cannot witness its own effect"))
    live=filter(x->x ∉ index.invalid,cut)
    result=withdrawal_projection(index;withdrawn=live)
    lost=Set(result.isolated)
    protected=Set(result.preserved)
    receipts=map(asked) do id
        owner=get(index.owners,id,nothing)
        if isnothing(owner) || id in index.invalid
            return (;id,status=:unavailable,reads=String[],survives=Int[])
        end
        refs=sort!(intersect(live,union(owner.reads,owner.proofs)))
        paths=get(owner.origin,:proof_paths,())
        valid=Int[j for (j,path) in pairs(paths) if isdisjoint(path,index.invalid)]
        survives=id in lost ? Int[] : filter(j->isdisjoint(paths[j],lost),valid)
        # A posted edge can be mandatory, locally replaceable, an already
        # invalid path, or an indirect input. Non-effects do not establish
        # dependence merely because the consumer was present.
        status=id in lost ? :withdrawn : id in protected && valid!=survives ? :preserved : :unchanged
        (;id,status,reads=refs,survives)
    end
    (;generation=index.generation,cut,live,receipts)
end

knowledge_reference(id) = startswith(id,"knowledge-source/") || startswith(id,"knowledge-use/")

# A single fibre proof is normally posted in exactly the same order as
# its live reads, with at most one additional parent. An exact match
# proves the set equality without constructing either union. All other
# representations (including overlap) retain the general set check.
function proof_postings_match(posted,paths,reads)
    if length(paths)==1
        path=only(paths)
        if isempty(posted)
            path==reads && return true
        elseif length(posted)==1 && length(reads)==length(path)+1
            parent=only(posted)
            hole=findfirst(==(parent),reads)
            if !isnothing(hole) && all(i->path[i]==reads[i+(i>=hole)],eachindex(path))
                return true
            end
        end
    end
    issetequal(union(posted,Iterators.flatten(paths)),reads)
end

# Dispatch once on the stored vector, not once for each reverse edge.
function knowledge_postings(index,id,reads)
    for ref in reads
        consumers=get(index.readers,ref,nothing)
        (isnothing(consumers) || id ∉ consumers) && return false
    end
    true
end

# A source declaration is immutable. A knowledge use contains a mutable
# vector of reads, so check its binding and its reverse postings together.
# Anonymous raw inputs retain their producer's own eligibility checks.
function knowledge_registration(index,id,at,expected)
    owner=get(index.owners,id,nothing)
    (isnothing(owner) || id in index.invalid) && return nothing
    origin=owner.origin
    kind=get(origin,:kind,nothing)
    isempty(owner.proofs) && isempty(owner.watches) || return nothing
    if kind===:knowledge_source
        hasproperty(origin,:article) || return nothing
        article=origin.article
        b=article.body
        article.id==id && b.acquired<=at || return nothing
        if isnothing(expected)
            id=="knowledge-source/"*response_digest(b) || return nothing
        else
            # The request already checked this immutable body once.
            expected===article || return nothing
        end
        required=isempty(b.groups) ? b.parents : (b.parents...,b.groups...)
        paths=get(origin,:proof_paths,())
        if isempty(paths)
            hasproperty(origin,:required_reads) && return nothing
            posted=owner.reads
        else
            any(isempty,paths) && return nothing
            posted=mandatory_proof_reads(owner,paths)
            proof_postings_match(posted,paths,owner.reads) &&
                any(p->isdisjoint(p,index.invalid),paths) || return nothing
        end
        issetequal(posted,required) && isdisjoint(posted,index.invalid) || return nothing
        parents=b.parents
        time=b.acquired
    elseif kind===:knowledge_use
        hasproperty(origin,:body) || return nothing
        b=origin.body
        isnothing(expected) && b.at<=at && b.source in b.reads &&
            b.reads==owner.reads && id=="knowledge-use/"*response_digest(b) &&
            !hasproperty(origin,:proof_paths) && isdisjoint(b.reads,index.invalid) || return nothing
        parents=b.reads
        time=b.at
    else
        return nothing
    end
    knowledge_postings(index,id,owner.reads) || return nothing
    (;parents,time)
end

# Trace only declared sources and actual knowledge receipts reachable
# from this request. A live catalogue entry alone cannot stand in for a
# withdrawn, detached, future or incompletely registered parent.
function knowledge_authorized(index,article,at,reads)
    source=knowledge_registration(index,article.id,at,article)
    isnothing(source) && return false
    related(r)=r!=article.id && knowledge_reference(r)
    if isempty(source.parents) && !any(related,reads)
        return true
    end
    pending=Tuple{String,Int}[(p,source.time) for p in source.parents]
    for ref in reads
        related(ref) && push!(pending,(ref,at))
    end
    seen=Dict{String,Int}()
    while !isempty(pending)
        ref,limit=pop!(pending)
        if haskey(seen,ref)
            seen[ref]<=limit || return false
            continue
        end
        node=knowledge_registration(index,ref,limit,nothing)
        isnothing(node) && return false
        seen[ref]=node.time
        for parent in node.parents
            knowledge_reference(parent) && push!(pending,(parent,node.time))
        end
    end
    true
end

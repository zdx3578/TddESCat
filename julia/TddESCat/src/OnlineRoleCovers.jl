include("SparseRoleCovers.jl")

# At a confirmed receipt only, try the live construction method for the
# existing count-key reader. The current input cannot be a training source.
function receipt_role_method(index,groups,event,before)
    entries=receipt_source_entries(index,groups,event,before)
    memo=role_memory()
    previous=isnothing(memo) ? nothing : memo.last
    isnothing(memo) || (memo.last=nothing)
    isnothing(entries) && return nothing
    ids=(entries[1].definition,entries[2].definition)
    if !isnothing(previous) && previous.ids==ids &&
            all(confirmation_group(groups,r)==g for (r,g) in zip(previous.reads,previous.origins))
        source=previous
    else
        sources=[entry.material for entry in entries]
        learned=derive_role_cover(sources,groups;withdrawn=index.invalid)
        learned.status==:generated || return nothing
        call=bind_role_cover(learned.method)
        rule=role_comparison(call)
        !isnothing(rule) && rule.left==:representative && rule.right==:right || return nothing
        parents=[method_owner(t.family,id) for (t,id) in zip(sources,ids)]
        owner="role-cover/"*learned.definition
        scope=Tuple(sort!(unique([parents;learned.method.reads;learned.method.sources;learned.definition])))
        # Only immutable wire data survives. No evidence object or mutable
        # call tree is shared with future deliveries.
        source=(;learned.definition,ids,owner,scope,call=freeze_role_call(call),rule,
            reads=Tuple(learned.method.reads),origins=Tuple(learned.method.origins),
            inputs=Tuple((;t.event,definition=id) for (t,id) in zip(sources,ids)))
    end
    role_source_live(source,index,groups,event,before) || return nothing
    if !haskey(index.owners,source.owner)
        register_consumer!(index,source.owner,(;kind=:role_cover,source.definition);reads=source.scope)
    end
    isnothing(memo) || (memo.last=source)
    return source
end

function role_source_live(source,index,groups,event,before)
    source.owner ∉ index.invalid && isdisjoint(source.scope,index.invalid) &&
        isdisjoint(source.origins,index.invalid) &&
        all(confirmation_group(groups,r)==g for (r,g) in zip(source.reads,source.origins)) || return false
    for r in (event,before)
        g=confirmation_group(groups,r)
        g isa String && !isempty(g) && g ∉ source.origins && g ∉ index.invalid &&
            r ∉ source.reads && r ∉ index.invalid || return false
    end
    return true
end

# The consumer verifies the original obligation, not the transformed key.
# Equal keys must reconstruct the complete requested coordinate in each
# transition group. Every omitted column remains observable in this check.
function verified_count_projection(rows,proof)
    proof.status in (:covered,:no_conflict) && isempty(proof.unresolved) || return false
    cols=proof.selected
    issorted(cols) && allunique(cols) && all(k->k in 1:2,cols) || return false
    length(proof.deletion)==length(cols) || return false
    for r in proof.requirements
        i,j=r.source
        1<=i<j<=length(rows) && rows[i][3:4]==rows[j][3:4] || return false
        # Match the ordered, exact distinction without allocating a set
        # per source pair. Repeated and reordered clauses retain their ids.
        n=0
        for column in 1:2
            rows[i][column]==rows[j][column] && continue
            n+=1
            n<=length(r.columns) && r.columns[n]==column || return false
        end
        n==length(r.columns) || return false
    end
    for (d,k) in zip(proof.deletion,cols)
        d.column==k && any(r->d.source==r.source && k in r.columns &&
            (length(cols)==1 || length(r.columns)==1),proof.requirements) || return false
    end
    # If both coordinates are retained, decoding is literally projection
    # of the full key. A reduced key must still reconstruct *all* rows.
    length(cols)==2 && rows isa Vector{NTuple{4,Int}} && return true
    seen=Dict{NTuple{4,Int},NTuple{2,Int}}()
    for (x,y,a,b) in rows
        point=(x,y)
        key=(a,b,1 in cols ? x : 0,2 in cols ? y : 0)
        get!(seen,key,point)==point || return false
    end
    return true
end

function receipt_count_plan!(request,phase,rows)
    if !isnothing(request)
        (;index,groups,event,before)=request
        if !isassigned(request.producer)
            request.producer[]=receipt_role_method(index,groups,event,before)
        end
        source=request.producer[]
        if !isnothing(source) && role_source_live(source,index,groups,event,before)
            solved=receipt_role_projection(source,rows,groups,event,before)
            proof=solved.proof
            if verified_count_projection(rows,proof) && source.owner ∉ index.invalid
                push!(request.deliveries,(;phase,solved.definition,solved.work,proof.selected))
                return (;proof,selected=Tuple(proof.selected.-1))
            end
        end
    end
    # A missing or withdrawn constructor still owes the original answer.
    return count_key_cover(rows,(2,3),(0,1),(0,1))
end

function ingest_discovery_receipt!(check,traces,pattern,index,groups,event,before,version;guard=nothing)
    request=version>=6 ? (;index,groups,event,before,guard,producer=Ref{Any}(),deliveries=NamedTuple[]) : nothing
    version>=4 && receipt_cover_traces!(traces,pattern;request)
    parent=nothing
    if !isnothing(request) && !isempty(request.deliveries)
        source=request.producer[]
        check["role_cover"]=(;version=1,reader="count_decoder",inputs=collect(source.inputs),
            method=source.definition,request.deliveries)
        if length(last(request.deliveries).selected)>1
            parent=(;source.owner,reads=collect(source.reads))
        end
    end
    sources=publish_discovery_traces!(index,traces,event;before,role_parent=parent)
    publish_receipt_guard!(check,guard,sources)
    isempty(sources) || (check["discovery_sources"]=sources)
    return nothing
end

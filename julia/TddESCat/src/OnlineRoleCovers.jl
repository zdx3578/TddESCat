# At a confirmed receipt only, try the live construction method for the
# existing count-key reader. The current input cannot be a training source.
function receipt_role_method(index,groups,event,before)
    sources=available_discovery_sources(index,[event,before];groups,role_inputs=true)
    length(sources)==2 || return nothing
    learned=derive_role_cover(sources,groups;withdrawn=index.invalid)
    learned.status==:generated || return nothing
    parents=[method_owner(t.family,id) for (t,id) in zip(sources,learned.method.sources)]
    owner="role-cover/"*learned.definition
    scope=[parents;learned.method.reads;learned.method.sources;learned.definition]
    owner ∉ index.invalid && isdisjoint(scope,index.invalid) || return nothing
    if !haskey(index.owners,owner)
        register_consumer!(index,owner,(;kind=:role_cover,learned.definition);reads=scope)
    end
    return (;learned,owner,scope,
        inputs=[(;t.event,definition=id) for (t,id) in zip(sources,learned.method.sources)])
end

# The consumer verifies the original obligation, not the transformed key.
# Equal keys must reconstruct the complete requested coordinate in each
# transition group. Every omitted column remains observable in this check.
function verified_count_projection(rows,proof)
    proof.status in (:covered,:no_conflict) && isempty(proof.unresolved) || return false
    cols=proof.selected
    issorted(cols) && allunique(cols) && all(k->k in 1:2,cols) || return false
    getproperty.(proof.deletion,:column)==cols || return false
    for r in proof.requirements
        i,j=r.source
        1<=i<j<=length(rows) && rows[i][3:4]==rows[j][3:4] &&
            r.columns==findall(k->rows[i][k]!=rows[j][k],1:2) || return false
    end
    all(d->any(r->d.source==r.source && intersect(cols,r.columns)==[d.column],proof.requirements),
        proof.deletion) || return false
    seen=Dict{Tuple,NTuple{2,Int}}()
    for (x,y,a,b) in rows
        point=(x,y)
        key=(a,b,Tuple(point[k] for k in cols))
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
        if !isnothing(source) && source.owner ∉ index.invalid && isdisjoint(source.scope,index.invalid)
            cases=[(;event,before,context=(a,b),inputs=(;x,y),answer=(x,y)) for (x,y,a,b) in rows]
            solved=generate_role_cover(source.learned,cases,groups;withdrawn=index.invalid)
            if solved.status in (:covered,:no_conflict)
                proof=solved.material.cover
                if verified_count_projection(rows,proof) && source.owner ∉ index.invalid
                    push!(request.deliveries,(;phase,solved.definition,solved.work,proof.selected))
                    return (;proof,selected=Tuple(proof.selected.-1))
                end
            end
        end
    end
    # A missing or withdrawn constructor still owes the original answer.
    return count_key_cover(rows,(2,3),(0,1),(0,1))
end

function ingest_discovery_receipt!(check,traces,pattern,index,groups,event,before,version)
    request=version>=6 ? (;index,groups,event,before,producer=Ref{Any}(),deliveries=NamedTuple[]) : nothing
    version>=4 && receipt_cover_traces!(traces,pattern;request)
    parent=nothing
    if !isnothing(request) && !isempty(request.deliveries)
        source=request.producer[]
        check["role_cover"]=(;version=1,reader="count_decoder",source.inputs,
            method=source.learned.definition,request.deliveries)
        if length(last(request.deliveries).selected)>1
            parent=(;source.owner,reads=source.learned.method.reads)
        end
    end
    sources=publish_discovery_traces!(index,traces,event;before,role_parent=parent)
    isempty(sources) || (check["discovery_sources"]=sources)
    return nothing
end

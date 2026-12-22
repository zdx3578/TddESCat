# A local diagram is scoped to one question and population. Its vertices
# name different readers, its order compares their induced input partitions.
function local_refinements(ids,columns;scope,reads,use=:predict,origins=nothing)
    !isempty(ids) && allunique(ids) && !isempty(reads) && all(x->!isempty(x),reads) ||
        throw(ArgumentError("Unbound local refinement"))
    dependencies=sort!(unique(String[reads...]))
    domain=semantic_hash((;scope,ids,dependencies,use=String(use)))
    d=DimensionDefinition(:reading,:observation,"partition";comparison=:refines,uses=(use,))
    values=Dict{String,OrderValue}()
    classes=Dict{String,Vector{String}}()
    representatives=Dict{String,String}()
    for name in sort!(collect(keys(columns)))
        cells=columns[name]
        length(cells)==length(ids) || throw(ArgumentError("Unaligned local reading"))
        known=[(id,x) for (id,x) in zip(ids,cells) if !isnothing(x)]
        complete=length(known)==length(ids)
        v=order_value(d,domain,known;possible=complete ? known : nothing)
        values[name]=v
        # Quotient only total columns, using their equality pattern rather
        # than display labels. Keep every program for future re-evaluation.
        labels=Dict{String,Int}()
        pattern=complete ? canonical_bytes([get!(labels,canonical_bytes(x),length(labels)+1) for x in cells]) : ""
        rep=complete ? get!(representatives,pattern,name) : name
        push!(get!(Vector{String},classes,rep),name)
    end
    nodes=sort!(collect(keys(classes)))
    finer=Dict(k=>Set{String}() for k in nodes)
    comparisons=Dict{Tuple{String,String},NamedTuple}()
    for (i,a) in enumerate(nodes), j in i+1:length(nodes)
        b=nodes[j]
        proof=compare_dimension_scopes(values[a],values[b];use)
        comparisons[(a,b)]=proof
        proof.relation==:strictly_finer && push!(finer[a],b)
        proof.relation==:strictly_coarser && push!(finer[b],a)
    end
    covers=Tuple{String,String}[]
    for a in nodes
        indirect=Set{String}()
        for b in finer[a]
            union!(indirect,finer[b])
        end
        for b in sort!(collect(setdiff(finer[a],indirect)))
            push!(covers,(a,b))
        end
    end
    # Commit to the actual columns as well as their provenance. Forked
    # prefixes with equal event counts must not share stale proofs.
    evaluation=semantic_hash((;domain,columns))
    revision=evaluation
    if !isnothing(origins)
        keys(origins)==keys(columns) || throw(ArgumentError("Missing local column roots"))
        allowed=Set(dependencies)
        for (name,path) in origins
            length(path)==length(ids) || throw(ArgumentError("Missing local position"))
            for (i,refs) in pairs(path)
                refs isa AbstractVector && !isempty(refs) && all(in(allowed),refs) ||
                    throw(ArgumentError("Unbound local proof input"))
            end
        end
        origins=deepcopy(origins)
        revision=semantic_hash((;domain,columns,origins))
    end
    return (;domain,evaluation,revision,dependencies,origins,use,values,classes,comparisons,covers)
end

function local_order_proof(diagram,left,right;use=diagram.use,invalid=())
    a,b=diagram.values[left],diagram.values[right]
    if !isempty(invalid)
        if !isnothing(diagram.origins)
            for key in (left,right), (at,refs) in pairs(diagram.origins[key])
                pos=findfirst(in(invalid),refs)
                isnothing(pos) || return order_proof(unknown_truth,:lost_position,(;key,at,source=refs[pos]))
            end
        elseif !isdisjoint(diagram.dependencies,invalid)
            return order_proof(unknown_truth,:unbound_dependencies)
        end
    end
    # Identity refers to a single reading in this frozen diagram, including
    # its missing cells. It is never inferred just from matching bounds.
    if left==right && use==diagram.use && a.definition.comparison==:refines
        return order_proof(proven,:same_reading,(diagram.revision,left))
    end
    return dimension_order(a,b;use)
end

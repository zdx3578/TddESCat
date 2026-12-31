# The selected footprint already has a bijection between its two
# endpoints. Restricting to it preserves the support equations: no
# omitted position can map inside it. The guard of an observed equation
# is its row, never a colour or a predeclared object identity.
function selection_constraints(before,source,target;limit=4096)
    source.offsets==target.offsets && length(source.offsets)==length(source.paint)==length(target.paint) &&
        !isempty(source.offsets) && limit>0 || throw(ArgumentError("Unaligned support"))
    alphabet=sort!(union(source.paint,target.paint))
    codes=Dict(c=>i for (i,c) in pairs(alphabet))
    occurrences=Dict{Point,NTuple{3,Int}}()
    for (p,c,d) in zip(source.offsets,source.paint,target.paint)
        c==d && continue
        key=minmax(codes[c],codes[d])
        if haskey(occurrences,key)
            i,j,n=occurrences[key]
            occurrences[key]=(i,j,n+1)
        else
            occurrences[key]=(index(before,source.origin.+p),index(before,target.origin.+p),1)
        end
    end
    isempty(occurrences) && return nothing
    equations=sort!(collect(keys(occurrences)))
    rows=[occurrences[e] for e in equations]
    width=length(alphabet)
    request=(;width,pairs=equations,excluded=Int[])
    quotient=only(N.member_quotients!(N.CHANNEL[],[request]))
    projection=quotient.projection
    # Each fibre can be chosen or omitted independently. Solve for
    # alternative connecting rows inside one fibre at a time. Never
    # expand the product of choices across unrelated components.
    blocks=NamedTuple[]
    for label in quotient.allowed
        members=findall(==(label),projection)
        length(members)>1 || continue
        guards=Int[i for (i,(a,b)) in pairs(equations) if projection[a]==label]
        together=Point[equations[i] for i in guards]
        independent=Point[(first(members),findfirst(==(j),projection)) for j in quotient.allowed if j!=label]
        edges=NTuple{3,Int}[(equations[i]...,i) for i in guards]
        basis=intersect(quotient.forest,guards)
        length(basis)==length(members)-1 || error("Disconnected membership proof")
        # Every proper cut crosses a row of this tree. In particular
        # each single deletion has a concrete violating pair of sites.
        deletion=Point[(v,first(i for i in basis if v in equations[i])) for v in members]
        solutions=Vector{Int}[]
        if length(guards)==length(basis)
            # A tree has exactly one spanning basis, regardless of rank.
            push!(solutions,basis)
        elseif length(guards)<ndigits(limit;base=2)
            proof=repair_joins(width,edges,together,independent;limit)
            proof.status=="complete" && basis in proof.solutions || error("Unverified joining alternatives")
            solutions=sort!(proof.solutions)
        end
        status=isempty(solutions) ? "limited" : "complete"
        push!(blocks,(;members,guards,together,independent,basis,deletion,status,solutions))
    end
    (;step=target.origin.-source.origin,alphabet,equations,rows,projection,blocks)
end

# Once a real observation has been bound, different absolute member
# translations can refute the shared translation while a translated
# support with internal reassignment remains necessary. Unknown parts
# cannot supply either a positive or a negative translation constraint.
function relation_revision(colors,id,ref,event,command,before,after;limit=4096)
    length(colors)>1 || return nothing
    size(before)==size(after) && !isempty(before) && D.legal(command) && limit>0 &&
        allunique(colors) && all(!isempty,(id,ref,event)) || error("Unbound member revision")
    left,right=layers(before),layers(after)
    source=footprint(before,left,colors)
    isnothing(source) && return nothing
    target=footprint(after,right,colors)
    same=!isnothing(target) && target.offsets==source.offsets
    same && source.paint==target.paint && return nothing
    join=same ? selection_constraints(before,source,target;limit) : nothing
    parts=displacements((;colors),left,right)
    known=findall(!isnothing,parts)
    split=length(known)>1 && !allequal(parts[known]) ?
        split_problem((;colors=colors[known]),parts[known]) : nothing
    isnothing(join) && isnothing(split) && return nothing
    body=(;version=1,authority=false,event,command,id,ref,colors,extent=size(before),
        prior=Residual.raster_hash(before),received=Residual.raster_hash(after),
        same,parts,known,split,join)
    (;body...,seal=T.semantic_hash(body))
end

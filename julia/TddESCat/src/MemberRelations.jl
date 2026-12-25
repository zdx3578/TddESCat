# The permanent public binding is a list of pixels per role. An arrow is
# one directed, labelled neighbour read inside a role. Its row endpoints
# must use the same displacement as the individual pixels. Only observed
# equality edges are counted. An absent edge is a constraint, not support.
function relation_transport(sites,members,mapping)
    n=length(sites)
    rejected(reason;details...)=
        (;version=1,status=:conflict,first_conflict=(;reason,details...))
    n==length(members) || return rejected(:arity)
    seen=Set{Address}()
    shapes=Dict{Vector{Address},Int}()
    counts=Int[]
    labels=Int[]
    rows=0
    for (i,group) in pairs(members)
        !isempty(group) && sites[i]==first(group) && issorted(group) ||
            return rejected(:role;role=i)
        for p in group
            p in seen && return rejected(:multiplicity;role=i,p)
            push!(seen,p)
        end
        offsets=footprint(group)
        # Comparing every offset, including negative space, proves equality
        # of translated point sets without expanding pairs of possible maps.
        # The labelled adjacency table then has one program per footprint.
        label=get!(shapes,offsets) do
            domain=Set(offsets)
            push!(counts,count(pair->pair[1].+pair[2] in domain,Iterators.product(offsets,Neighbors)))
            length(counts)
        end
        rows+=counts[label]
        push!(labels,label)
    end
    left=BitSet()
    right=BitSet()
    for (block,b) in pairs(mapping.blocks)
        length(b.sources)==length(b.targets)>0 || return rejected(:block_size;block)
        target=BitSet(b.targets)
        for (side,domain,ids) in ((:source,left,b.sources),(:target,right,b.targets)),i in ids
            1<=i<=n && i ∉ domain || return rejected(:coverage;block,side,role=i)
            push!(domain,i)
        end
        origin=first(b.sources)
        for i in Iterators.flatten((b.sources,b.targets))
            labels[i]==labels[origin] && continue
            before,after=Set(members[origin]),Set(members[i])
            shift=sites[i].-sites[origin]
            # Recover the first concrete failing row, in either direction.
            for p in sort!(collect(union(before,Set(q.-shift for q in after))))
                q=p.+shift
                for d in Neighbors
                    a=p in before && p.+d in before
                    z=q in after && q.+d in after
                    a==z || return rejected(:arrow;block,origin,role=i,p,q,d,
                        read_then_move=a ? q.+d : nothing,move_then_read=z ? q.+d : nothing)
                end
                (p in before)==(q in after) || return rejected(:vertex;block,origin,role=i,p,q)
            end
            return rejected(:shape;block,origin,role=i)
        end
        if !isempty(mapping.move)
            length(mapping.move)==n || return rejected(:map_size)
            for i in b.sources
                mapping.move[i] in target || return rejected(:binding;block,role=i)
            end
        end
    end
    length(left)==length(right)==n || return rejected(:coverage)
    isempty(mapping.move) || isperm(mapping.move) || return rejected(:bijection)
    (;version=1,status=rows==0 ? :no_edges : :commutes,roles=n,vertices=length(seen),
      rows,templates=length(counts),template_rows=sum(counts),generators=length(Neighbors),
      bindings=mapping.alternatives==1 ? :unique : :ambiguous,first_conflict=nothing)
end

# A prediction of a uniform block is falsified by a split even when the
# causal source of its colour remains ambiguous. Cross-role adjacency,
# geometry of the whole orbit and hidden identities are never claimed.
function inspect_relations(members,frame)
    rows=0
    broken=0
    split=Int[]
    first_conflict=nothing
    for (i,group) in pairs(members)
        length(group)>1 || continue
        domain=Set(group)
        start=broken
        for p in group,d in Neighbors
            q=p.+d
            q in domain || continue
            rows+=1
            a=pixel(frame,p)
            b=pixel(frame,q)
            a==b && continue
            broken+=1
            isnothing(first_conflict) && (first_conflict=(;role=i,p,q,d,a,b))
        end
        broken==start || push!(split,i)
    end
    (;status=rows==0 ? :no_edges : broken==0 ? :preserved : :split,
      rows,broken,split,first_conflict)
end

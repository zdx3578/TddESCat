# One observation can permit several dispositions. A block is safe to
# merge only when their whole intersection is inhabited. In particular a
# minimal obstruction need not be a pair. Columns describe observed values,
# never the disposition of the new input.
function common_choices(choices,indices)
    live=copy(choices[first(indices)])
    for i in Iterators.drop(indices,1)
        intersect!(live,choices[i])
        isempty(live) && break
    end
    return live
end

function joint_obstruction(choices,indices)
    isempty(common_choices(choices,indices)) || return nothing
    core=copy(indices)
    for i in Iterators.reverse(indices)
        length(core)==1 && break
        trial=filter(!=(i),core)
        isempty(common_choices(choices,trial)) && (core=trial)
    end
    return core
end

function first_obstruction(columns,choices,projection,scans)
    blocks=Dict{Vector{Int},Vector{Int}}()
    for i in eachindex(choices)
        value=Int[columns[k][i] for k in projection]
        push!(get!(Vector{Int},blocks,value),i)
    end
    best=nothing
    width=length(columns)+1
    for group in sort!(collect(values(blocks));by=first)
        length(group)>1 || continue
        # A binary disagreement with a unique distinguishing column
        # forces that read. Scan only within unsolved blocks and stop
        # once adding another pair cannot narrow the branching factor.
        isempty(common_choices(choices,group)) || continue
        for (u,i) in pairs(group),v in 1:u-1
            k=group[v]
            isdisjoint(choices[i],choices[k]) || continue
            scans[]+=1
            n=0
            for col in columns
                n+=col[i]!=col[k]
                n>=width && break
            end
            if n<width
                width=n
                best=[k,i]
                n<=1 && return best
            end
        end
        # Pairwise overlap does not license merging a whole block.
        isnothing(best) && return joint_obstruction(choices,group)
    end
    return best
end

# The children of a failed projection need only split its particular
# obstruction. Breadth first search visits all strict subsets first. A
# successful projection therefore removes its whole upward closure.
function joint_refinements(columns,choices;limit=4096)
    all(c->length(c)==length(choices),columns) || throw(DimensionMismatch("Unaligned joint evidence"))
    all(c->!isempty(c),choices) || throw(ArgumentError("Unresolved isolated observation"))
    limit>=1 || throw(ArgumentError("No refinement search allowed"))
    queue=[Int[]]
    visited=Set(queue)
    minimal=Vector{Int}[]
    first_conflict=Int[]
    checked=0
    scans=Ref(0)
    for candidate in queue
        any(p->issubset(p,candidate),minimal) && continue
        checked+=1
        conflict=first_obstruction(columns,choices,candidate,scans)
        if isnothing(conflict)
            push!(minimal,candidate)
            continue
        end
        isempty(candidate) && (first_conflict=conflict)
        separated=false
        for (k,column) in pairs(columns)
            any(i->column[i]!=column[first(conflict)],conflict) || continue
            separated=true
            next=sort!([candidate;k])
            next in visited && continue
            any(p->issubset(p,next),minimal) && continue
            length(queue)<limit || return (;status="limited",first_conflict,checked,pairs_scanned=scans[],minimal=Vector{Int}[])
            push!(visited,next)
            push!(queue,next)
        end
        # This core cannot be split by *any* conjunction in the vocabulary.
        separated || return (;status="inseparable",first_conflict,checked,pairs_scanned=scans[],minimal=Vector{Int}[])
    end
    return (;status="complete",first_conflict,checked,pairs_scanned=scans[],minimal=sort!(minimal))
end

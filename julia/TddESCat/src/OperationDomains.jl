"""Finite preconditions of a specified operation. Nothing here claims that an
environment implements that operation. Column numbers index checks, not members
that may be dropped from the operation itself."""
module OperationDomains
import ..TddESCat as T
const N=T.NativeActionCategory
const Point=NTuple{2,Int}

function minimal_checks(rows;limit=nothing)
    isnothing(limit) || T.positive_integer(limit) || throw(ArgumentError("Invalid work allowance"))
    clauses=T.minimal_guard_clauses(rows)
    frontier=T.GuardFrontier("",1,[BitSet()],Set{Tuple}([()]),BitSet[],BitSet[])
    visited=T.advance_guard_subsets!(frontier,clauses,rows,eachindex(rows);max_work=limit)
    complete=frontier.cursor>length(frontier.queue)
    checks=sort!(collect.(frontier.solutions);lt=T.guard_clause_less)
    (;checks,complete,visited)
end

function equivalent_checks(columns,truth;limit=nothing)
    # Each violating occurrence forces at least one of its failing checks.
    # Repeated clauses can share work but retain the first concrete witness.
    all(c->length(c)==length(truth),columns) || throw(DimensionMismatch())
    causes=Dict{BitSet,Int}()
    for i in eachindex(truth)
        if truth[i]
            all(c->c[i],columns) || error("Precondition lost a legal input")
        else
            missed=BitSet(j for j in eachindex(columns) if !columns[j][i])
            isempty(missed) && error("Incomplete precondition")
            get!(causes,missed,i)
        end
    end
    rows=sort!(collect(keys(causes));lt=T.guard_clause_less)
    result=minimal_checks(rows;limit)
    witnesses=map(result.checks) do checks
        [begin
            pos=findfirst(clause->j in clause && length(intersect(clause,checks))==1,rows)
            isnothing(pos) && error("Redundant implementation check")
            (;column=j,occurrence=causes[rows[pos]])
        end for j in checks]
    end
    (;result...,witnesses,constraints=length(rows))
end

"""Pull each defined subobject back to a common input, then intersect.
Expansion and arrow checks are performed on the actual occurrence order."""
function intersection(scope,ids,columns;worker=nothing,alternatives=false,limit=nothing)
    !isempty(scope) && !isempty(columns) && allunique(ids) &&
        all(v->length(v)==length(ids) && all(x->x isa Bool,v),columns) ||
        throw(ArgumentError("Invalid preimage family"))
    admissible=trues(length(ids))
    requests=NamedTuple[]
    for (i,col) in enumerate(columns)
        if !isnothing(worker)
            push!(requests,(;scope=string(scope,"/",i),ids,condition=admissible,effect=col))
        end
        admissible=admissible .& col
    end
    proofs=isempty(requests) ? NamedTuple[] : N.predicate_regions!(worker,requests)
    if !isempty(proofs)
        pulled=trues(length(ids))
        for (i,proof) in pairs(proofs)
            proof.complete && pulled==requests[i].condition || error("Unbound inverse image")
            fill!(pulled,false)
            pulled[proof.rows[5]].=true
        end
        pulled==admissible || error("Wrong preimage intersection")
        admissible=pulled
    end
    programs=alternatives ? equivalent_checks(columns,admissible;limit) : nothing
    (;admissible,programs,proofs,native=!isempty(proofs))
end

@inline destination(anchor::Point,offset::Point) =
    (Base.Checked.checked_add(anchor[1],offset[1]),Base.Checked.checked_add(anchor[2],offset[2]))
@inline function write_failure(allowed,anchor::Point,offsets)
    for (i,delta) in pairs(offsets)
        target=destination(anchor,delta)
        allowed(target) || return (;member=i,target)
    end
    nothing
end
@inline visible(frame,(x,y))=0<=x<size(frame,2) && 0<=y<size(frame,1)

function write_preimage(screen,offsets;worker=nothing,alternatives=false,limit=nothing)
    !isempty(offsets) && allunique(offsets) && all(p->p isa Point,offsets) &&
        all(p->p isa Point,screen) || throw(ArgumentError("Invalid write ports"))
    carrier=Set{Point}(screen)
    # Build only reachable reference points, including anchors outside the
    # screen. No rectangle, border coordinates or direction are supplied.
    images=map(offsets) do (dx,dy)
        Set{Point}((Base.Checked.checked_sub(x,dx),Base.Checked.checked_sub(y,dy)) for (x,y) in carrier)
    end
    anchors=sort!(collect(reduce(union,images)))
    columns=[BitVector(a in image for a in anchors) for image in images]
    ids=[string(x,",",y) for (x,y) in anchors]
    scope=T.semantic_hash(("complete_write",sort!(collect(carrier)),offsets))
    domain=intersection(scope,ids,columns;worker,alternatives,limit)
    allowed=p->p in carrier
    for (i,a) in pairs(anchors)
        isnothing(write_failure(allowed,a,offsets))==domain.admissible[i] ||
            error("Preimage differs from the write operation")
    end
    (;scope,anchors,columns,domain...,legal=anchors[domain.admissible])
end

function frame_writes(frame,members;kwargs...)
    !isempty(members) && all(p->p isa Point && visible(frame,p),members) ||
        throw(ArgumentError("No visible source support"))
    offsets=[p.-first(members) for p in members]
    screen=[(x-1,y-1) for y in axes(frame,1) for x in axes(frame,2)]
    write_preimage(screen,offsets;kwargs...)
end
end

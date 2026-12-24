# Each row is known before the associated target. A coordinate may be zero.
# Only the polarity (was this write correct?) is learned after the receipt.
const Readout = NTuple{7,Int}
const Distinctions = Tuple{Int,Int,Int} # minimum mask, cross pairs, inseparable pairs
mutable struct Revision
    accepted::Set{Readout}
    rejected::Set{Readout}
    mask::Int
    allowed::Set{Readout}
end
Revision()=Revision(Set{Readout}(),Set{Readout}(),0,Set{Readout}())

function readout(context,scope,previous,phase,source,frame)
    index=findfirst(==(-2),(scope[1]...,scope[2]...))
    binding=(context[1]...,context[2]...)[index]
    column,row,prior,observed=source
    # Encode the four adjacent public readings injectively, including boundaries.
    surroundings=0
    for (horizontal,vertical) in ((-1,0),(1,0),(0,-1),(0,1))
        screen_row=row+1+vertical
        screen_column=column+1+horizontal
        value=checkbounds(Bool,frame,screen_row,screen_column) ?
            Int(frame[screen_row,screen_column]) : 256
        surroundings=257*surroundings+value
    end
    (binding,column,row,prior,observed,length(rows_at(previous,phase)),surroundings)
end

project_readout(values,mask)=ntuple(field->iszero(mask & (1<<(field-1))) ? 0 : values[field],7)
const COVER_ORDER=sort!(collect(0:127);by=mask->(count_ones(mask),mask))

# Incremental with respect to the set of witnessed rows. The external
# experiment solves the same finite diagram independently with FinSetsForCAP.
function julia_cover(problems)
    answers=Distinctions[]
    for problem in problems
        differences=BitSet()
        unresolved=0
        for positive in problem.accepted, negative in problem.rejected
            difference=0
            for field in 1:7
                positive[field]!=negative[field] && (difference |= 1<<(field-1))
            end
            iszero(difference) ? (unresolved+=1) : push!(differences,difference)
        end
        mask=first(candidate for candidate in COVER_ORDER if
            all(difference->!iszero(candidate & difference),differences))
        push!(answers,(mask,length(problem.accepted)*length(problem.rejected),unresolved))
    end
    answers
end

function install_cover!(problem,answer)
    mask,pairs,unresolved=answer
    0<=mask<=127 && pairs==length(problem.accepted)*length(problem.rejected) ||
        error("invalid pullback cardinality")
    problem.mask=mask
    empty!(problem.allowed)
    # A positive witnessing the identical input as a negative remains unresolved.
    # Do not remove an unrelated readout in the same projection fiber.
    union!(problem.allowed,(project_readout(row,mask) for row in problem.accepted if !(row in problem.rejected)))
    count(row->row in problem.accepted,problem.rejected)==unresolved ||
        error("wrong inseparable witness count")
    for row in problem.rejected
        project_readout(row,mask) in problem.allowed &&
            error("unseparated counterexample")
    end
end

function permits(problem,values)
    values in problem.rejected && return false
    isempty(problem.rejected) && return true
    isempty(problem.accepted) && return false
    project_readout(values,problem.mask) in problem.allowed
end

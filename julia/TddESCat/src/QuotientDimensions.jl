# A descriptor is a public reading, with a separate codebook for the
# observed domain. No fitted value is used as a new pre-action input.
const QuotientPoint = NTuple{2,Int}
struct QuotientInput
    command::Command
    previous::Command
    center::QuotientPoint
    count::Int
    windows::Int
    frame::Matrix{UInt8}
end

function quotient_input(previous,frame,command)
    cells=previous.endpoint
    if isempty(cells)
        center=(-1,-1)
    else
        columns=extrema(first,cells)
        rows=extrema(cell->cell[2],cells)
        center=(sum(columns)÷2,sum(rows)÷2)
    end
    QuotientInput(command,previous.command,center,length(cells),length(previous.windows),frame)
end

struct QuotientSample
    input::QuotientInput
    endpoint::Vector{Edit}
    before::String
    event::String
end

# A screen coordinate, a current click and the previous effect center are
# different frames. Never interpret an inactive slot as observed equality.
function quotient_origin(input,reference)
    reference===:screen && return (0,0)
    reference===:member && input.count>0 && return input.center
    reference===:click && input.command[1]==6 && return Base.tail(input.command)
    error("unbound reference")
end

function quotient_read(input,program)
    field,operation,argument=program
    if field===:relative_cell
        column,row=quotient_origin(input,operation) .+ argument
        checkbounds(Bool,input.frame,row+1,column+1) || return nothing
        return Int(input.frame[row+1,column+1])
    end
    if field===:public_cell
        return Int(input.frame[argument])
    end
    value=if field===:current_kind
        input.command[1]
    elseif field===:previous_kind
        input.previous[1]
    elseif field===:edit_count
        input.count
    elseif field===:window_count
        input.windows
    elseif field===:location
        input.center
    elseif field===:click
        Base.tail(input.command)
    elseif field===:previous_click
        Base.tail(input.previous)
    elseif field===:displacement
        Base.tail(input.command) .- Base.tail(input.previous)
    elseif field===:from_effect
        Base.tail(input.command) .- input.center
    else
        error("unknown public input")
    end
    operation===:identity && return value
    operation===:class && return get(argument,value,nothing)
    operation===:column && return value[1]
    operation===:row && return value[2]
    operation===:size && return gcd(abs(value[1]),abs(value[2]))
    operation===:direction && return value .÷ max(1,gcd(abs(value[1]),abs(value[2])))
    operation===:side && return sign.(value)
    error("unknown read program")
end

function quotient_codes(values)
    ids=Dict{Any,Int}()
    [get!(ids,value,length(ids)+1) for value in values]
end

struct QuotientAxis
    program::Tuple
    values::Vector{Any}
    column::Vector{Int}
end

function quotient_axis(inputs,program)
    values=Any[quotient_read(input,program) for input in inputs]
    QuotientAxis(program,values,quotient_codes(values))
end

function primitive_quotient_axes(inputs)
    input=first(inputs)
    fields=Symbol[:current_kind,:previous_kind,:edit_count,:window_count]
    input.count>0 && push!(fields,:location)
    input.command[1]==6 && push!(fields,:click)
    input.previous[1]==6 && push!(fields,:previous_click)
    input.previous[1]==6 && input.command[1]==6 && push!(fields,:displacement)
    input.count>0 && input.command[1]==6 && push!(fields,:from_effect)
    [quotient_axis(inputs,(field,:identity,nothing)) for field in fields]
end

# Learn several quotients of ONE axis. The old value is the only key at
# inference. An unseen key in a learned finite map has no value. Arithmetic
# reads may additionally extrapolate, subject to independent settlement.
function coarsen_quotient_axis(axis,inputs,purposes)
    result=QuotientAxis[]
    width=maximum(axis.column)
    width>2 || return result
    field=axis.program[1]
    if first(axis.values) isa QuotientPoint
        for method in (:column,:row,:direction,:size,:side)
            child=quotient_axis(inputs,(field,method,nothing))
            1<maximum(child.column)<width && push!(result,child)
        end
    end
    # Two values can agree for one purpose (e.g. how much changes)
    # while disagreeing for another (which new values occur).
    seen=Set{Vector{Int}}()
    for purpose in purposes
        profiles=[BitSet() for _ in 1:width]
        for position in eachindex(inputs)
            push!(profiles[axis.column[position]],purpose[position])
        end
        classes=quotient_codes(profiles)
        1<maximum(classes)<width || continue
        classes in seen && continue
        push!(seen,classes)
        mapping=Dict(value=>classes[label] for (value,label) in zip(axis.values,axis.column))
        push!(result,quotient_axis(inputs,(field,:class,mapping)))
    end
    result
end

function quotient_conflict(columns,answers)
    first_seen=Dict{Vector{Int},Int}()
    for position in eachindex(answers)
        key=Int[column[position] for column in columns]
        old=get!(first_seen,key,position)
        answers[position]!=answers[old] && return (old,position)
    end
    (0,0)
end

# Synthesize one additional necessary read from a concrete collision. Only
# differing addresses on the two BEFORE screens may become candidates.
# Rank by separated contradictory pairs in the current equal-input classes.
function invent_quotient_axes!(axes,inputs,answers)
    invented=0
    while true
        columns=[axis.column for axis in axes]
        left,right=quotient_conflict(columns,answers)
        left==0 && return invented
        conflicts=[(first,second) for first in eachindex(inputs) for second in first+1:length(inputs)
                   if answers[first]!=answers[second] && all(column->column[first]==column[second],columns)]
        separable=findfirst(pair->inputs[pair[1]].frame!=inputs[pair[2]].frame,conflicts)
        isnothing(separable) && return invented
        left,right=conflicts[separable]
        before,other=inputs[left].frame,inputs[right].frame
        winner=0
        best=0
        for address in eachindex(before)
            before[address]==other[address] && continue
            gain=count(pair->inputs[pair[1]].frame[address]!=inputs[pair[2]].frame[address],conflicts)
            if gain>best
                best=gain
                winner=address
                best==length(conflicts) && break
            end
        end
        winner==0 && return invented
        push!(axes,quotient_axis(inputs,(:public_cell,:at,winner)))
        invented+=1
    end
end

# Grow a joint reading only by splitting an actual obstruction. A solution
# prunes its supersets, never another incomparable solution. All column
# aliases are retained for re-evaluation on new inputs.
function quotient_minima(columns,answers)
    queue=[Int[]]
    visited=Set(queue)
    solutions=Vector{Int}[]
    for key in queue
        any(solution->issubset(solution,key),solutions) && continue
        left,right=quotient_conflict(columns[key],answers)
        if left==0
            push!(solutions,key)
            continue
        end
        for index in eachindex(columns)
            columns[index][left]==columns[index][right] && continue
            child=sort!([key;index])
            child in visited && continue
            push!(visited,child)
            push!(queue,child)
        end
    end
    solutions
end

# A counterexample to the coarser, command-only question may already
# be separated by an exact coordinate. Look for a transportable reading
# at the smallest observed distinguishing displacement from its role.
function relative_distinction(inputs,witness,reference)
    left,right=witness
    origins=quotient_origin.(inputs,Ref(reference))
    lower=(-minimum(first,origins),-minimum(last,origins))
    height,width=size(first(inputs).frame)
    upper=(width-1-maximum(first,origins),height-1-maximum(last,origins))
    function different(horizontal,vertical)
        probe(index)=inputs[index].frame[origins[index][2]+vertical+1,origins[index][1]+horizontal+1]
        probe(left)!=probe(right)
    end
    for radius in 0:max(width,height)
        result=QuotientAxis[]
        for vertical in max(-radius,lower[2]):min(radius,upper[2])
            horizontal=radius-abs(vertical)
            for displacement in (horizontal==0 ? (0,) : (-horizontal,horizontal))
                lower[1]<=displacement<=upper[1] || continue
                different(displacement,vertical) || continue
                program=(:relative_cell,reference,(displacement,vertical))
                push!(result,quotient_axis(inputs,program))
            end
        end
        isempty(result) || return result
    end
    QuotientAxis[]
end
is_invented_read(axis)=axis.program[1] in (:relative_cell,:public_cell)

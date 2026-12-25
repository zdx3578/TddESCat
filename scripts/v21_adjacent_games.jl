# Standalone native protocol. Python owns the public SDK. The solver sees only
# receipt fields, no game name or server state. Use the identical Julia kernel.
include(joinpath(@__DIR__,"..","julia","TddESCat","src","AdjacentEffects.jl"))
using .AdjacentEffects: Command, Memory, choose, concrete, settle, observe!, boundary!

# All emitted strings below are field names, generated symbols or numeric IDs.
emit(stream,value::Integer)=print(stream,value)
emit(stream,value::Bool)=print(stream,value ? "true" : "false")
emit(stream,::Nothing)=print(stream,"null")
function emit(stream,value::Union{Symbol,AbstractString})
    text=string(value)
    occursin(r"^[a-zA-Z_0-9.-]*$",text) || error("unsafe protocol token")
    print(stream,'"',text,'"')
end
function emit(stream,values::Union{AbstractVector,Tuple})
    print(stream,'[')
    for (number,value) in enumerate(values)
        number>1 && print(stream,',')
        emit(stream,value)
    end
    print(stream,']')
end
function emit(stream,values::NamedTuple)
    print(stream,'{')
    for (number,key) in enumerate(keys(values))
        number>1 && print(stream,',')
        emit(stream,key)
        print(stream,':')
        emit(stream,values[key])
    end
    print(stream,'}')
end
function reply(value)
    buffer=IOBuffer()
    emit(buffer,value)
    println(String(take!(buffer)))
    flush(stdout)
end

include(joinpath(@__DIR__,"v21_progress.jl"))
include(joinpath(@__DIR__,"v21_native_solver.jl"))
function main(solve,location,compare)
    memory=Memory(;solve)
    capture=0
    track=Exploration()
    pending=nothing
    frame=zeros(UInt8,0,0)
    allowed=Int[]
    before="0"
    for line in eachline()
        if line=="start"
            capture+=1
            boundary!(memory)
            track=Exploration()
            pending=nothing
            frame=zeros(UInt8,0,0)
            before="0"
            continue
        end
        if line=="choose"
            isnothing(pending) || error("duplicate dispatch")
            pending=pursue!(track,memory,frame,allowed,compare)
            command=pending.forecast.command
            reply((;action=command,pending.forecast,pending.route))
            continue
        end
        header,number,aligned,height,width,level,state,available,pixels=split(line)
        header=="observe" || error("unknown operation")
        rows,columns=parse(Int,height),parse(Int,width)
        buffer=hex2bytes(pixels)
        frames=[permutedims(view(buffer3,:,:,phase)) for buffer3 in (reshape(buffer,columns,rows,:),)
                for phase in axes(buffer3,3)]
        allowed=available=="-" ? Int[] : parse.(Int,split(available,','))
        continuous=aligned=="1"
        if parse(Int,level)!=track.level
            track=Exploration(level=parse(Int,level))
        end
        if !continuous
            track.last=nothing
            track.last_gain=0
            track.idle=0
        end
        if isnothing(pending)
            continuous && error("missing predecessor")
            boundary!(memory)
            reply((;))
        elseif !continuous
            boundary!(memory)
            reply((;continuous,changed=0,windows=length(frames),pairs=0,abstractions=0,
                    revisions=0,predicted=0,hits=0,covered=false,exact=false,adopted=pending.route.changed,
                    target_hit=false,detail=(;interrupted=true,unsettled=pending.forecast.predicted)))
        else
            change=concrete(String(number),before,pending.forecast.command,frame,frames)
            score=settle(pending.forecast,change)
            location[]=(string(capture),parse(Int,number))
            detail=observe!(memory,change,frame)
            AdjacentEffects.remember_effect!(track.archive,frame,change,pending.route.clock)
            excluded=Set(Base.tail(edit) for edit in pending.route.clock)
            learn_control!(track,change.command,frame,filter(edit->edit ∉ excluded,change.endpoint))
            relation=RelationalGoals.settle!(track.relations,change.command,pending.route.relation,frame,last(frames))
            actual=Set(change.endpoint)
            target_hit=!isempty(pending.route.target) && all(edit->Base.tail(edit) in actual,pending.route.target)
            reply((;continuous,score...,detail.pairs,detail.abstractions,detail.revisions,
                   adopted=pending.route.changed,target_hit,relation,detail))
        end
        frame=last(frames)
        before=String(number)
        pending=nothing
    end
end
length(ARGS)==3 || error("expected GAP binary, GAP root and evidence directory")
with_native_solver(main,ARGS...;dispatch=true)

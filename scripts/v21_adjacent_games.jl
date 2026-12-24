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

function menu(frame,allowed,attempts,clicks)
    # Use only screen coordinates. Test a new location and allow revisiting
    # locations with actual observed effects. Never interpret a color as a role.
    commands=Command[]
    for action in allowed
        if action==6
            height,width=size(frame)
            height==width==64 || error("screen coordinates are not aligned")
            next=findmin(point->get(clicks,point,0),CartesianIndices(frame))[2]
            push!(commands,(action,next[2]-1,next[1]-1))
            for point in keys(clicks)
                push!(commands,(action,point[2]-1,point[1]-1))
            end
        else
            push!(commands,(action,-1,-1))
        end
    end
    sort!(unique!(commands);by=command->(get(attempts,command[1],0),get(clicks,
        CartesianIndex(command[3]+1,command[2]+1),0),command))
    # Test each legal command, then exploit confirmed edits within a single
    # exposure of the least used command. The isolated command never trains a pair.
    minimum_count=get(attempts,first(commands)[1],0)
    filter!(command->get(attempts,command[1],0)<=minimum_count+1,commands)
    commands
end

function main()
    memory=Memory()
    attempts=Dict{Int,Int}()
    clicks=Dict{CartesianIndex{2},Int}()
    pending=nothing
    frame=zeros(UInt8,0,0)
    allowed=Int[]
    before="0"
    for line in eachline()
        if line=="start"
            boundary!(memory)
            empty!(attempts)
            empty!(clicks)
            pending=nothing
            frame=zeros(UInt8,0,0)
            before="0"
            continue
        end
        if line=="choose"
            isnothing(pending) || error("duplicate dispatch")
            choices=menu(frame,allowed,attempts,clicks)
            pending=choose(memory,frame,choices)
            command=pending.forecast.command
            attempts[command[1]]=get(attempts,command[1],0)+1
            if command[1]==6
                point=CartesianIndex(command[3]+1,command[2]+1)
                clicks[point]=get(clicks,point,0)+1
            end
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
            detail=observe!(memory,change,frame)
            actual=Set(change.endpoint)
            target_hit=!isempty(pending.route.target) && all(edit->Base.tail(edit) in actual,pending.route.target)
            reply((;continuous,score...,detail.pairs,detail.abstractions,detail.revisions,
                   adopted=pending.route.changed,target_hit,detail))
        end
        frame=last(frames)
        before=String(number)
        pending=nothing
    end
end
main()

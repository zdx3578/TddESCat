# Read only the original public stream. Each dispatch contains the actual
# command and its ordered menu. The alternative receipt is never provided.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
using .AdjacentEffects: Memory, Command, freeze, boundary!, observe!, concrete,
    patch_scan!, command_key
function competing(memory,frame,issued,commands)
    maximum(Base.tail(issued))>=0 || return nothing
    # Change exactly one bound parameter. Original menu order breaks ties.
    choices=Tuple{Int,Int}[]
    for (index,other) in enumerate(commands)
        first(issued)==first(other) || continue
        fields=findall(field->issued[field]!=other[field],1:length(issued))
        length(fields)==1 || continue
        field=only(fields)
        min(issued[field],other[field])>=0 || continue
        push!(choices,(abs(issued[field]-other[field]),index))
    end
    isempty(choices) && return nothing
    commands[last(minimum(choices))]
end
function information(memory,frame,alternative)
    other=freeze(memory,frame,alternative)
    all(in(memory.seen),other.reads) || error("non-prefix read")
    changes=Dict((column,row)=>observed for (phase,column,row,_,observed) in other.edits if phase==0)
    fibers=get(memory.fibers,command_key(alternative),nothing)
    # A missing write is not a prediction of no change. Require a complete
    # replayed endpoint or independent positive evidence of an unchanged value.
    readings=isnothing(fibers) ? nothing : patch_scan!(fibers,frame,nothing,nothing,alternative)
    (;other,changes,readings)
end
function emit_contrast(source,step,issued,alternative,one,two)
    chosen=one.other
    (;other,changes,readings)=two
    for (phase,column,row,prior,observed) in chosen.edits
        phase==0 || continue
        value=get(changes,(column,row),-1)
        if value<0 && (other.recurrent || (other.conflicts==0 && !isnothing(readings) &&
                                          readings[row+1,column+1]==prior))
            value=prior
        end
        println(join((source,step,issued...,alternative...,column,row,prior,observed,value),'\t'))
    end
end
function contrast()
    memory=Memory()
    source=""
    frame=zeros(UInt8,0,0)
    before="0"
    pending=nothing
    for line in eachline()
        parts=split(line)
        if first(parts)=="start"
            isnothing(pending) || error("unresolved boundary")
            boundary!(memory)
            source=String(parts[2])
            before="0"
            frame=zeros(UInt8,0,0)
        elseif first(parts)=="choose"
            isnothing(pending) || error("duplicate dispatch")
            issued=Tuple(parse.(Int,split(parts[3],',')))
            menu=Command[Tuple(parse.(Int,split(item,','))) for item in parts[4:end]]
            issued in menu || error("invalid command")
            if isempty(ARGS)
                alternative=competing(memory,frame,issued,menu)
                isnothing(alternative) || emit_contrast(source,parts[2],issued,alternative,
                    information(memory,frame,issued),information(memory,frame,alternative))
            elseif ARGS==["--menu"]
                # Every admissible oriented one-coordinate intervention on this
                # menu. An agent choosing the pair cannot see the issued command.
                pairs=[(left,right) for left in menu for right in menu
                       if first(left)==first(right) && count(identity, left .!= right)==1 &&
                       minimum(Base.tail(left))>=0 && minimum(Base.tail(right))>=0]
                inputs=Dict(command=>information(memory,frame,command)
                            for command in menu if any(pair->command in pair,pairs))
                for (left,right) in pairs
                    emit_contrast(source,parts[2],left,right,inputs[left],inputs[right])
                end
            else
                error("unknown contrast mode")
            end
            pending=issued
        elseif first(parts)=="observe"
            _,number,aligned,action,column,row,height,width,pixels=parts
            command=Tuple(parse.(Int,(action,column,row)))
            (isnothing(pending) ? command==(0,-1,-1) : command==pending) || error("command mismatch")
            images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
            frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
            if aligned=="1"
                observe!(memory,concrete(String(number),before,command,frame,frames),frame)
            else
                boundary!(memory)
            end
            pending=nothing
            before=String(number)
            frame=last(frames)
        else
            error("unexpected record")
        end
    end
    isnothing(pending) || error("missing receipt")
end
contrast()

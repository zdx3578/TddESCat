# Input comes exclusively from v21_cap_stream.py, one historical round per invocation.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
using .AdjacentEffects: TemporalKey, time_explains, freeze, settle, concrete, observe!, boundary!
include(joinpath(@__DIR__,"../../scripts/v21_native_solver.jl"))

function paired_freeze(memory,frame,command)
    materialized=get(memory.fibers,TemporalKey,nothing)
    revised=freeze(memory,frame,command)
    all(in(memory.seen),revised.reads) || error("non-prefix read")
    if first(command)==7
        isempty(revised.edits) && isempty(revised.confirmed) || error("undo not isolated")
    end
    isnothing(materialized) && return (revised,revised)
    sequence=materialized.sequence
    any(edit->time_explains(sequence,edit),revised.confirmed) && error("time-only control")
    previous=sequence.forecast
    try
        sequence.forecast=empty(previous)
        return (freeze(memory,frame,command),revised)
    finally
        sequence.forecast=previous
    end
end

function run_sequence(solve,location,report)
    memory=AdjacentEffects.Memory(;solve)
    source=""
    frame=zeros(UInt8,0,0)
    before="0"
    active=nothing
    println(report,"capture\tstep\taction\tcolumn\trow\tchanged\told_exact\told_hits\told_wrong\told_covered\texact\thits\twrong\tcovered\tadded\tadded_hits\tremoved\tremoved_hits\tcontrol_removed")
    for line in eachline()
        fields=split(line)
        kind=first(fields)
        if kind=="reset"
            isnothing(active) || error("pending action at reset")
            source=String(fields[2])
            frame=zeros(UInt8,0,0)
            before="0"
            boundary!(memory)
        elseif kind=="command"
            isnothing(active) && !isempty(frame) || error("unexpected command")
            command=Tuple(parse.(Int,fields[2:4]))
            active=paired_freeze(memory,frame,command)
        elseif kind=="observe"
            _,number,aligned,height,width,pixels=fields
            images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
            frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
            if aligned=="0"
                boundary!(memory)
                isempty(memory.fibers) || error("boundary retained a temporal index")
            else
                original,revised=active
                location[]=(source,parse(Int,number))
                change=concrete(String(number),before,revised.command,frame,frames)
                scores=map(forecast->settle(forecast,change),active)
                endpoints=map(forecast->Set(Base.tail(edit) for edit in forecast.edits if first(edit)==0),active)
                added=setdiff(endpoints[2],endpoints[1])
                removed=setdiff(endpoints[1],endpoints[2])
                claims=setdiff(original.confirmed,revised.confirmed)
                issubset(revised.confirmed,original.confirmed) || error("introduced control authority")
                actual=Set(change.endpoint)
                counts=[value for score in scores for value in (Int(score.exact),score.hits,score.wrong,Int(score.covered))]
                println(report,join((source,number,revised.command...,length(actual),counts...,
                    length(added),length(intersect(added,actual)),length(removed),
                    length(intersect(removed,actual)),length(claims)),'\t'))
                observe!(memory,change,frame)
            end
            active=nothing
            before=String(number)
            frame=last(frames)
        else
            error("invalid stream")
        end
    end
    isnothing(active) || error("unsettled command")
end

function main()
    gap,root,output=ARGS
    mkdir(output)
    with_native_solver(gap,root,output) do solve,location
        open(joinpath(output,"sequence.tsv"),"w") do report
            run_sequence(solve,location,report)
        end
    end
end
main()

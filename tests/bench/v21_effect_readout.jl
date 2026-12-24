# Read v21_cap_stream.py --levels in commit order. Freeze BOTH forecasts
# before reading the next line. Every actual transition is learned once.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
using .AdjacentEffects: Memory, EffectArchive, boundary!, effect_forecast, concrete, settle,
    remember_effect!, observe!, TemporalKey, time_explains, Edit
include(joinpath(@__DIR__,"../../scripts/v21_native_solver.jl"))

function replay_effects(solve,location,report)
    memory=Memory(;solve)
    archive=EffectArchive()
    level=-1
    frame=zeros(UInt8,0,0)
    capture=before=""
    active=nothing
    println(report,"capture\tstep\taction\tcolumn\trow\tchanged\tbase_hits\tbase_wrong\tbase_exact\thits\twrong\texact\tdistance\twitnesses\tcandidates\tinserted\tdisputed\tdisputed_hits")
    for line in eachline()
        fields=split(line)
        if fields[1]=="reset"
            isnothing(active) || error("reset during pending commitment")
            capture=String(fields[2])
            frame=zeros(UInt8,0,0)
            level=-1
            boundary!(memory)
        elseif fields[1]=="command"
            isnothing(active) && !isempty(frame) || error("unexpected action")
            command=Tuple(parse.(Int,fields[2:4]))
            unchanged=falses(size(frame))
            binding=effect_forecast(archive,memory,frame,command,unchanged)
            original=falses(size(frame))
            AdjacentEffects.freeze(memory,frame,command;unchanged=original)==binding.base || error("mutated prediction")
            all(source->parse(Int,source)<=parse(Int,before),binding.prediction.reads) || error("non-prefix read")
            all(in(archive.events),binding.transfer.witnesses) || error("out of scope")
            binding.prediction.confirmed==binding.base.confirmed || error("unverified control")
            first(command)==7 && (!isempty(binding.prediction.edits) || any(unchanged)) && error("undo leak")
            active=(;binding...,original)
        elseif fields[1]=="observe"
            _,number,aligned,height,width,current,pixels=fields
            images=reshape(hex2bytes(pixels),parse(Int,width),parse(Int,height),:)
            frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
            if parse(Int,current)!=level
                aligned=="0" || error("continuous level change")
                archive=EffectArchive()
                level=parse(Int,current)
            end
            if aligned=="0"
                boundary!(memory)
            else
                (;base,prediction,transfer,original)=active
                location[]=(capture,parse(Int,number))
                change=concrete(String(number),before,base.command,frame,frames)
                actual=Set(change.endpoint)
                previous=settle(base,change)
                result=settle(prediction,change)
                increment=Set(transfer.inserted)
                matched=intersect(increment,actual)
                length(increment)==length(transfer.inserted) && result.hits==previous.hits+length(matched) &&
                    result.wrong==previous.wrong+length(increment)-length(matched) || error("unexplained edit")
                disputed(edit)=original[edit[2]+1,edit[1]+1]
                count(disputed,increment)==transfer.disputed || error("untracked hold")
                println(report,join((capture,number,base.command...,length(actual),
                    previous.hits,previous.wrong,Int(previous.exact),result.hits,result.wrong,Int(result.exact),
                    transfer.distance,length(transfer.witnesses),transfer.candidates,length(increment),
                    transfer.disputed,count(disputed,matched)),'\t'))
                temporal=get(memory.fibers,TemporalKey,nothing)
                clock=[edit for edit in prediction.edits if first(edit)==0 && !isnothing(temporal)
                       && time_explains(temporal.sequence,edit)]
                remember_effect!(archive,frame,change,clock)
                observe!(memory,change,frame)
            end
            active=nothing
            frame=last(frames)
            before=String(number)
        else
            error("unexpected input")
        end
    end
    isnothing(active) || error("unsettled action")
end
function main()
    gap,root,output=ARGS
    mkdir(output)
    with_native_solver(gap,root,output) do solve,location
        open(joinpath(output,"effects.tsv"),"w") do report
            replay_effects(solve,location,report)
        end
    end
end
main()

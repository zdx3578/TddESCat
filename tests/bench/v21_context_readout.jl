# Same-prefix comparison, independent of command selection. No post-action
# frames enter a binding until all predictions have been frozen.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
using .AdjacentEffects: Memory, EffectArchive, boundary!, context_forecast, concrete, settle,
    remember_effect!, observe!, TemporalKey, time_explains, Edit
include(joinpath(@__DIR__,"../../scripts/v21_native_solver.jl"))

function replay_context(solve,location,report)
    memory=Memory(;solve)
    archive=EffectArchive()
    level=-1
    frame=zeros(UInt8,0,0)
    capture=before=""
    active=nothing
    println(report,join(split("capture step action column row changed original_hits original_wrong original_exact hits wrong exact spatial_hits spatial_wrong local_hits local_wrong tested opposed mixed separated recovered source horizontal vertical positives negatives guards guarded_hits guarded_wrong conflicts disputed gained lost ties ambiguous"),'\t'))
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
            active=context_forecast(archive,memory,frame,command,unchanged)
            (;prediction,original,context)=active
            all(source->parse(Int,source)<=parse(Int,before),prediction.reads) || error("non-prefix read")
            choice=context.spatial.choice
            if !isempty(choice.source)
                all(in(archive.events),[choice.source;choice.positive;choice.negative]) || error("out of scope")
                all(frame[row+1,column+1]==value for (column,row,value) in choice.guards) || error("guard failed")
            end
            prediction.confirmed==original.confirmed || error("unverified control")
            all(!unchanged[row+1,column+1] for (column,row,_,_) in [context.spatial.added;context.local_edits]) ||
                error("false hold")
            first(command)==7 && (!isempty(prediction.edits) || any(unchanged)) && error("undo leak")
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
                (;original,prediction,context)=active
                (;spatial,local_edits,conflicts,disputed)=context
                choice=spatial.choice
                location[]=(capture,parse(Int,number))
                change=concrete(String(number),before,original.command,frame,frames)
                actual=Set(change.endpoint)
                previous=settle(original,change)
                result=settle(prediction,change)
                spatial_hits=count(in(actual),spatial.added)
                local_hits=count(in(actual),local_edits)
                spatial_wrong=length(spatial.added)-spatial_hits
                local_wrong=length(local_edits)-local_hits
                result.hits==previous.hits+spatial_hits+local_hits &&
                    result.wrong==previous.wrong+spatial_wrong+local_wrong || error("unexplained edit")
                guarded=!isempty(choice.guards)
                println(report,join((capture,number,original.command...,length(actual),
                    previous.hits,previous.wrong,Int(previous.exact),result.hits,result.wrong,Int(result.exact),
                    spatial_hits,spatial_wrong,local_hits,local_wrong,spatial.tested,spatial.opposed,spatial.mixed,
                    spatial.separated,spatial.recovered,choice.source,choice.offset...,length(choice.positive),
                    length(choice.negative),length(choice.guards),guarded*spatial_hits,guarded*spatial_wrong,
                    conflicts,disputed,Int(result.exact && !previous.exact && !isempty(actual)),
                    Int(previous.exact && !result.exact && !isempty(actual)),
                    Int(length(spatial.sources)>1),length(spatial.ambiguous)),'\t'))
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
        open(joinpath(output,"context.tsv"),"w") do report
            replay_context(solve,location,report)
        end
    end
end
main()

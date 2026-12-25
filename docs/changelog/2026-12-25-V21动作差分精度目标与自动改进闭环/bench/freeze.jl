# First argument is the formal source checkout. The second provides the native GAP bridge.
include(joinpath(abspath(ARGS[1]),"julia","TddESCat","src","AdjacentEffects.jl"))
include(joinpath(abspath(ARGS[2]),"scripts","v21_native_solver.jl"))
const Effects=AdjacentEffects
function encode(forecast)
    # In the observed domain endpoints are non-negative and exact. Never silently drop duplicates.
    rows=String[]
    sites=Set{Tuple{Int,Int}}()
    for (phase,column,row,prior,value) in forecast.edits
        phase==0 || continue
        (column,row) in sites && error("duplicate predicted position")
        push!(sites,(column,row))
        push!(rows,join((column,row,prior,value),','))
    end
    isempty(rows) ? (forecast.expects_empty ? "hold" : "unknown") : join(rows,' ')
end

function predict(memory,archive,frame,command,menu)
    adjacent=Effects.freeze(memory,frame,command)
    common=Effects.common_forecast(memory.history,frame,command,menu)
    standalone=Effects.joint_prediction(adjacent,common)
    formal=Effects.apply_common(adjacent,common;decision=standalone)
    context=Effects.context_forecast(archive,memory,frame,command,falses(size(frame)))
    enriched=Effects.joint_prediction(context.prediction,common)
    combined=Effects.apply_common(context.prediction,common;decision=enriched)
    spatial=context.context.spatial
    readouts=(adjacent,formal,context.original,context.prediction,combined)
    extra=(standalone,enriched,spatial.tested,spatial.opposed,spatial.mixed,spatial.separated,
           spatial.recovered,length(spatial.ambiguous),context.context.conflicts,
           context.context.disputed,Int(adjacent.recurrent),length(spatial.added),length(context.context.local_edits))
    (;readouts,extra)
end
function drive(solve,location,output)
    memory=Effects.Memory(;solve)
    archive=Effects.EffectArchive()
    frame=nothing
    level=-1
    menu=Int[]
    active=nothing
    before=nothing
    name=""
    windows=endpoints=anchors=receipts=0
    open(joinpath(output,"frozen.tsv"),"w") do frozen
        println(frozen,"capture\tstep\taction\tcolumn\trow\tadjacent\tformal\ttransfer\tcontext\tcombined\tstandalone\tenriched\ttested\topposed\tmixed\tseparated\trecovered\tambiguous\tconflicts\tdisputed\trecurrent\tspatial\tlocal")
        for line in eachline()
            fields=split(line)
            kind=fields[1]
            if kind=="begin"
                isnothing(active) || error("unsettled")
                name=String(fields[2])
                frame=before=nothing
                archive=Effects.EffectArchive()
                Effects.boundary!(memory)
                level=-1
                menu=Int[]
            elseif kind=="issue"
                isnothing(active) || error("outstanding command")
                step=parse(Int,fields[2])
                command=Tuple(parse.(Int,fields[3:5]))
                payload=nothing
                if first(command)!=0
                    first(command) in menu || error("illegal command")
                    payload=predict(memory,archive,frame,command,menu)
                    for forecast in payload.readouts
                        all(label->parse(Int,label)<step,forecast.reads) || error("future read")
                    end
                    println(frozen,join((name,step,command...,map(encode,payload.readouts)...,payload.extra...),'\t'))
                    flush(frozen)
                end
                active=(;step,command,payload)
                println("ready ",step)
                flush(stdout)
            elseif kind=="receipt"
                (;step,command,payload)=active
                number,aligned,height,width,current=parse.(Int,fields[2:6])
                step==number || error("step")
                images=reshape(hex2bytes(fields[7]),width,height,:)
                frames=[permutedims(view(images,:,:,phase)) for phase in axes(images,3)]
                if current!=level
                    aligned==0 || error("level boundary")
                    archive=Effects.EffectArchive()
                end
                boundary=aligned==1 ? :continuous : current!=level ? :level_boundary :
                    first(command)==7 ? :isolated : :terminal
                pattern=Effects.action_frame_diff(string(number),before,command,frame,frames;
                            boundary,menu,progress=(level,current))
                Effects.replay(pattern;visit=(index,image)->image==frames[index] || error("reconstruction"))==last(frames) || error("endpoint")
                receipts+=1
                windows+=count(delta->delta isa Vector{Effects.Edit},pattern.windows)
                endpoints+=!isnothing(pattern.endpoint)
                anchors+=count(delta->delta isa Effects.PublicImage,pattern.windows)
                if aligned==1
                    change=Effects.change_view(pattern)
                    location[]=(name,number)
                    temporal=get(memory.fibers,Effects.TemporalKey,nothing)
                    clock=[edit for edit in payload.readouts[4].edits if first(edit)==0 && !isnothing(temporal)
                           && Effects.time_explains(temporal.sequence,edit)]
                    Effects.remember_effect!(archive,frame,change,clock)
                    Effects.observe!(memory,change,frame;menu)
                else
                    Effects.boundary!(memory)
                end
                before=string(number)
                frame=last(frames)
                menu=parse.(Int,fields[8:end])
                level=current
                active=nothing
            else
                error("stream")
            end
        end
    end
    isnothing(active) || error("unsettled")
    write(joinpath(output,"rebuild.tsv"),"receipts\tendpoints\twindows\tanchors\n"*join((receipts,endpoints,windows,anchors),'\t')*"\n")
end
function main()
    source,experiment,gap,root,output=ARGS
    with_native_solver(gap,root,output) do solve,location
        drive(solve,location,output)
    end
end
main()

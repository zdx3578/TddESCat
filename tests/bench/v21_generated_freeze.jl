# The pinned replay protocol plus a sixth commitment from the live Julia
# predictor. The driver delivers no receipt until this action has been frozen.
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

function predict(memory,state,frame,command,menu,overlap)
    adjacent=Effects.freeze(memory,frame,command)
    common=Effects.common_forecast(memory.history,frame,command,menu)
    standalone=Effects.joint_prediction(adjacent,common)
    formal=Effects.apply_common(adjacent,common;decision=standalone)
    calls=questions=matches=0
    elapsed=0
    function equalize(pairs)
        started=time_ns()
        result=overlap(pairs)
        elapsed+=Int(time_ns()-started)
        calls+=1
        questions+=length(pairs)
        matches+=count(result)
        result
    end
    generated=Effects.generated_forecast(state,memory,frame,command,common;equalize)
    context=generated.context
    enriched=generated.trace.combination
    combined=generated.combined
    spatial=context.context.spatial
    readouts=(adjacent,formal,context.original,context.prediction,combined)
    extra=(standalone,enriched,spatial.tested,spatial.opposed,spatial.mixed,spatial.separated,
           spatial.recovered,length(spatial.ambiguous),context.context.conflicts,
           context.context.disputed,Int(adjacent.recurrent),length(spatial.added),length(context.context.local_edits))
    (;readouts,extra,generated,calls,questions,matches,elapsed)
end
function log_programs(io,name,step,payload,development=())
    trace=payload.generated.trace
    p=trace.programs
    for binding in p.bindings
        all(s->parse(Int,s)<step,binding.reads) &&
            all(s->s in development || parse(Int,s)<step,vcat(binding.support,binding.counterexamples)) ||
            error("future member binding")
    end
    all(s->parse(Int,s)<step,p.projected) || error("future projection")
    !isnothing(p.exterior) && !all(s->parse(Int,s)<step,p.exterior.sources) && error("future exterior")
    if !isnothing(p.section)
        s=p.section
        all(k->parse(Int,k)<step,vcat(s.sources,s.phase.exceptions)) || error("future section")
        !isnothing(s.source) && parse(Int,s.source)>=step && error("future template")
    end
    if !isnothing(p.block)
        all(k->parse(Int,k)<step,p.block.sources) || error("future block support")
        k=p.block.counterexample
        !isnothing(k) && parse(Int,k)>=step && error("future block stop")
    end
    held=sum((length(b.held) for b in p.bindings if b.status==:issued);init=0)
    labels=sort!([string(b.kind,".",b.status) for b in p.bindings])
    println(io,join((name,step,payload.calls,payload.questions,payload.matches,length(p.sweeps),
        length(p.projected),length(trace.proposed),length(trace.removed),isempty(labels) ? "-" : join(labels,","),
        held,isnothing(p.exterior) ? "-" : string(p.exterior.mode),
        isnothing(p.section) ? "-" : string(p.section.mode),
        isnothing(p.section) ? "-" : join((p.section.phase.period,p.section.phase.phase,
            p.section.phase.tick,p.section.offset,something(p.section.source,"-")),","),
        isnothing(p.block) ? "-" : string(p.block.mode),
        isnothing(p.block) ? "-" : join((p.block.source,p.block.dx,p.block.dy,
            p.block.w,p.block.h,something(p.block.counterexample,"-")),",")),'\t'))
    flush(io)
end
function drive(solve,location,overlap,programs,output;
        prepare=identity,commit=nothing,settle=nothing,development=(),compare=nothing)
    memory=Effects.Memory(;solve)
    state=Effects.GeneratedEffects()
    frame=nothing
    level=-1
    menu=Int[]
    active=nothing
    before=nothing
    name=""
    windows=endpoints=anchors=receipts=0
    elapsed=0
    println(programs,"capture\tstep\tequalizers\tpositions\tmatches\tsweeps\tprojected\tproposed\tremoved\tbindings\theld\texterior\tsection\tbinding\tblock\taxis")
    open(joinpath(output,"frozen.tsv"),"w") do frozen
        println(frozen,"capture\tstep\taction\tcolumn\trow\tadjacent\tformal\ttransfer\tcontext\tcombined\tstandalone\tenriched\ttested\topposed\tmixed\tseparated\trecovered\tambiguous\tconflicts\tdisputed\trecurrent\tspatial\tlocal\tgenerated")
        for line in eachline()
            fields=split(line)
            kind=fields[1]
            if kind=="begin"
                isnothing(active) || error("unsettled")
                name=String(fields[2])
                frame=before=nothing
                state=Effects.GeneratedEffects()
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
                    prepare(state)
                    payload=predict(memory,state,frame,command,menu,overlap)
                    if !isnothing(compare)
                        compare(name,step,command,frame,menu,memory,state,overlap,payload,only(fields[6:end]))
                    end
                    log_programs(programs,name,step,payload,development)
                    elapsed+=payload.elapsed
                    for forecast in (payload.readouts...,payload.generated.prediction)
                        all(label->parse(Int,label)<step,forecast.reads) || error("future read")
                    end
                    println(frozen,join((name,step,command...,map(encode,payload.readouts)...,payload.extra...,encode(payload.generated.prediction)),'\t'))
                    flush(frozen)
                    isnothing(commit) || commit(name,step,command,frame,payload)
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
                    state=Effects.GeneratedEffects()
                end
                boundary=aligned==1 ? :continuous : current!=level ? :level_boundary :
                    first(command)==7 ? :isolated : :terminal
                pattern=Effects.action_frame_diff(string(number),before,command,frame,frames;
                            boundary,menu,progress=(level,current))
                Effects.replay(pattern;visit=(index,image)->image==frames[index] || error("reconstruction"))==last(frames) || error("endpoint")
                if !isnothing(settle) && !isnothing(payload)
                    settle(name,number,payload,pattern,frames)
                end
                receipts+=1
                windows+=count(delta->delta isa Vector{Effects.Edit},pattern.windows)
                endpoints+=!isnothing(pattern.endpoint)
                anchors+=count(delta->delta isa Effects.PublicImage,pattern.windows)
                if aligned==1
                    change=Effects.change_view(pattern)
                    location[]=(name,number)
                    Effects.remember_generated!(state,memory,frame,change,payload.readouts[4])
                    Effects.observe!(memory,change,frame;menu)
                else
                    Effects.interrupt_generated!(state)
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
    write(joinpath(output,"member-cap.txt"),"elapsed_ns "*string(elapsed)*"\n")
    write(joinpath(output,"rebuild.tsv"),"receipts\tendpoints\twindows\tanchors\n"*join((receipts,endpoints,windows,anchors),'\t')*"\n")
end
function log_order(io,name,step,command,frame,payload)
    q=payload.generated.trace.ordered
    known=Set(payload.generated.prediction.reads)
    all(s->s in known && parse(Int,s)<step,Iterators.flatten((q.sources,q.counterexamples))) ||
        error("future phase source")
    q.version==1 || error("unsupported ordered program")
    phase(w)=isempty(w) ? "." : join((join(e,',') for e in w),' ')
    data=isempty(q.windows) ? "-" : join(phase.(q.windows),'|')
    println(io,join((name,step,q.version,q.status,q.unknown,something(q.count,0),
                     join(q.sources,','),join(q.counterexamples,','),data),'\t'))
    flush(io)
end

function log_order_score(io,name,step,payload,pattern,frames)
    q=payload.generated.trace.ordered
    score=Effects.settle_ordered(q,pattern.initial,frames,pattern)
    value(v)=isnothing(v) ? "-" : v isa Tuple ? join(v,',') : v
    println(io,join((name,step,(string(k,'=',value(v)) for (k,v) in pairs(score))...),'\t'))
    flush(io)
end

function replay_orders(solve,location,overlap,programs,output)
    open(joinpath(output,"ordered.tsv"),"w") do orders
        println(orders,"capture\tstep\tversion\tstatus\tunknown\tcount\tsources\tcounterexamples\twindows")
        open(joinpath(output,"order-scores.tsv"),"w") do scores
            commit=(args...)->log_order(orders,args...)
            settle=(args...)->log_order_score(scores,args...)
            drive(solve,location,overlap,programs,output;commit,settle)
        end
    end
end

function main()
    source,experiment,gap,root,output=ARGS
    with_native_solver(gap,root,output;dispatch=true) do solve,location,overlap
        open(joinpath(output,"programs.tsv"),"w") do programs
            if isdefined(Effects,:settle_ordered)
                replay_orders(solve,location,overlap,programs,output)
            else
                drive(solve,location,overlap,programs,output)
            end
        end
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    main()
end

# The ordinary issue is computed by the live driver before any path callback.
# Future parameters are a conditional query. Only this private cursor advances.
using SHA
include(joinpath(abspath(ARGS[2]),"tests","bench","v21_generated_freeze.jl"))

const PATH_FIELDS = ("capture","step","depth","action","column","row","next","before","after","net",
    "dependencies","equalizers","comparisons","matches","version","status","unknown","count","sources",
    "counterexamples","windows")

path_digest(x)=bytes2hex(sha256(vec(permutedims(x))))

# These are read-only evidence tables. Filtering, rolling indices and any other
# mutable query caches are isolated. A simulated step never enters a learner.
function path_cursor(memory,state)
    fibers=copy(memory.fibers)
    if haskey(fibers,Effects.TemporalKey)
        f=fibers[Effects.TemporalKey]
        fibers[Effects.TemporalKey]=Effects.FrameFibers(f.scales,f.reads,f.predecessor_counts,Effects.EditSequence())
    end
    cursor=Effects.Memory(nothing,memory.rules,memory.seen,memory.last_report,memory.examples,
        memory.alternatives,memory.revisions,fibers,memory.solve,memory.history,memory.generated)
    sweeps=Effects.SweepBank(state.sweeps.tracks,state.sweeps.history,state.sweeps.segment+1)
    # No observed adjacency or absolute clock after the root. A coordinate
    # may still be rebound from the predicted pixels and prefix-only rates.
    r=state.rebindings
    rebindings=Effects.RebindMemory(ntuple(i->getfield(r,i),fieldcount(typeof(r)))...)
    rebindings.observed=zeros(UInt8,0,0)
    ordered=Effects.OrderedBank(state.ordered.cases,0,copy(state.ordered.clock),copy(state.ordered.projected))
    branch=Effects.GeneratedEffects(state.archive,sweeps,rebindings,Effects.SectionHistory(),
        deepcopy(state.blocks),deepcopy(state.footprints),deepcopy(state.contact),deepcopy(state.orient),
        deepcopy(state.pair),deepcopy(state.heading),ordered,state.reads)
    cursor,branch
end

function path_image(frame,command,prediction,q)
    first(command)==7 && return nothing
    net=Effects.Edit[Base.tail(e) for e in prediction.edits if first(e)==0]
    # A complete ordered prediction can explicitly return to its starting
    # image even when the separate net forecast is unknown.
    isempty(net) && !prediction.expects_empty && isempty(q.windows) && return nothing
    result=Effects.write_edits!(copy(frame),net)
    if !isempty(q.windows)
        q.count==length(q.windows) || error("missing predicted phase")
        image=copy(frame)
        for changes in q.windows
            Effects.write_edits!(image,changes)
        end
        image==result || error("projected order and net differ")
    end
    result
end

function path_next(image,command,commands,i,menu)
    first(command)==7 && return :isolated
    isnothing(image) && return :no_prestate
    i==length(commands) && return i==5 ? :complete : :tail
    a,x,y=commands[i+1]
    a==7 && return :next_isolated
    a in menu || return :next_menu
    a==6 && !(0<=x<size(image,2) && 0<=y<size(image,1)) && return :next_extent
    :continue
end

function path_record(io,name,step,depth,command,reason,prior,after,payload)
    (;prediction,trace)=payload.generated
    q=trace.ordered
    ids=sort!(parse.(Int,prediction.reads))
    # Synthetic predecessors have negative labels. Each refers to an
    # earlier signed depth in this branch, never to a public event.
    all(x->-depth<x<step,ids) || error("read outside issuing prefix")
    for forecast in payload.readouts
        all(id->-depth<parse(Int,id)<step,forecast.reads) || error("future base read")
    end
    all(id->0<parse(Int,id)<step && id in prediction.reads,
        Iterators.flatten((q.sources,q.counterexamples))) || error("unwitnessed ordered forecast")
    log_programs(devnull,name,step,payload)
    phase(w)=isempty(w) ? "." : join((join(e,',') for e in w),' ')
    windows=isempty(q.windows) ? "-" : join(phase.(q.windows),'|')
    println(io,join((name,step,depth,command...,reason,path_digest(prior),
        isnothing(after) ? "-" : path_digest(after),encode(prediction),join(ids,','),
        payload.calls,payload.questions,payload.matches,q.version,q.status,q.unknown,
        something(q.count,0),join(q.sources,','),join(q.counterexamples,','),windows),'\t'))
end

function path_query(io,name,step,command,frame,menu,memory,state,overlap,payload,tail)
    commands=Effects.Command[command]
    if tail!="-"
        for entry in split(tail,'|')
            row=Tuple(parse.(Int,split(entry,',')))
            1<=first(row)<=7 || error("invalid conditional command")
            push!(commands,row)
        end
    end
    length(commands)<=5 || error("excess conditional commands")
    cursor=branch=nothing
    for (i,cmd) in pairs(commands)
        q=payload.generated.trace.ordered
        result=path_image(frame,cmd,payload.generated.prediction,q)
        reason=path_next(result,cmd,commands,i,menu)
        path_record(io,name,step,i,cmd,reason,frame,result,payload)
        reason==:continue || break
        if i==1
            cursor,branch=path_cursor(memory,state)
        end
        # Empty windows means that no phases are available for matching.
        # No unobserved frame is inserted, including for a presumed hold.
        cursor.previous=Effects.Change(string(-i),i==1 ? string(step-1) : string(1-i),cmd,
                                      size(frame),q.windows,Effects.edits(frame,result))
        branch.ordered.previous=first(cmd)
        frame=result
        payload=predict(cursor,branch,frame,commands[i+1],menu,overlap)
    end
    flush(io)
end

function freeze_paths()
    source,experiment,gap,root,output=ARGS
    with_native_solver(gap,root,output;dispatch=true) do solve,location,overlap
        open(joinpath(output,"programs.tsv"),"w") do programs
            open(joinpath(output,"paths.tsv"),"w") do io
                println(io,join(PATH_FIELDS,'\t'))
                compare=(args...)->path_query(io,args...)
                drive(solve,location,overlap,programs,output;compare)
            end
        end
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    freeze_paths()
end

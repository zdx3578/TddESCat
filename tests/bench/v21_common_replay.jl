# Production kernel over actual public receipts, comparing only identical
# issued commands. Commit the two forecasts before decoding the next image.
using CodecZlib, JSON, SHA
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const A=AdjacentEffects

function raw_frames(data)
    [permutedims(reduce(hcat,Vector{UInt8}.(f))) for f in data.frame]
end

function recompute(history)
    # Compute components from complete time columns without leader,
    # readers, incremental equivalence classes or cached membership.
    groups=Dict{A.Address,Vector{A.Address}}()
    active=Set{A.Address}()
    for event in history.events, edit in event.change.endpoint
        push!(active,edit[1:2])
    end
    images=[e.frame for e in history.events]
    push!(images,history.previous)
    while !isempty(active)
        point=pop!(active)
        group=A.Address[point]
        for p in group, delta in A.Neighbors
            q=p.+delta
            q in active || continue
            all(f->A.pixel(f,q)==A.pixel(f,point),images) || continue
            delete!(active,q)
            push!(group,q)
        end
        sort!(group)
        groups[first(group)]=group
    end
    groups==history.pieces || error("member drift")
    for (command,ids) in history.commands
        affected=Set(e[1:2] for i in ids for e in history.events[i].change.endpoint)
        sites=sort!([p for p in keys(groups) if p in affected])
        sig=history.signatures[command]
        sites==sig.sites || error("scope drift")
        classes=Dict{Tuple{Vector{A.Address},Vector{UInt8}},Int}()
        for (side,labels) in ((0,sig.input),(1,sig.output)), (i,p) in pairs(sites)
            column=UInt8[A.pixel(images[t+side],p) for t in ids]
            key=(A.footprint(groups[p]),column)
            get!(classes,key,labels[i])==labels[i] || error("false split")
        end
        allunique(values(classes)) || error("false merge")
    end
    true
end

function replay_file(file,out;recheck=true)
    memory=A.Memory()
    frame=nothing
    issued=prior=nothing
    command=(0,-1,-1)
    rows=0
    open(file) do input
        stream=GzipDecompressorStream(input)
        try
            for line in eachline(stream)
                event=JSON.parse(line)
                n=event.number
                value=event.value
                if event.kind=="reset"
                    A.boundary!(memory)
                    frame=prior=issued=nothing
                    command=(0,-1,-1)
                    continue
                elseif event.kind=="dispatch"
                    isnothing(issued) || error("duplicate dispatch")
                    command=Tuple(Int.(value.action))
                    command[1] in prior.available_actions || error("illegal command")
                    base=@timed A.freeze(memory,frame,command)
                    common=@timed A.common_forecast(memory.history,frame,command,prior.available_actions)
                    update=@timed A.apply_common(base.value,common.value)
                    issued=(;old=base.value,new=update.value,common=common.value)
                    println(out,JSON.json((;kind="forecast",n,command,old=base.value.edits,new=update.value.edits,
                        expects_empty=(base.value.expects_empty,update.value.expects_empty),
                        common=common.value,combination=A.joint_prediction(base.value,common.value),
                        base_time=base.time,common_time=common.time+update.time,
                        common_bytes=common.bytes+update.bytes)))
                    flush(out)
                    continue
                elseif event.kind!="receipt"
                    continue
                end
                action=value.action_input
                action.id==command[1] && (action.id!=6 || (action.data.x,action.data.y)==command[2:3]) ||
                    error("public echo differs")
                images=raw_frames(value)
                if isnothing(prior)
                    boundary=:reset
                    before=nothing
                    level=value.levels_completed
                else
                    boundary=value.levels_completed!=prior.levels_completed ? :level_boundary :
                        value.state!="NOT_FINISHED" ? :terminal : :continuous
                    before=string(n-1)
                    level=prior.levels_completed
                end
                pattern=A.action_frame_diff(string(n),before,command,frame,images;boundary,
                    progress=(level,value.levels_completed))
                counts=A.pattern_counts(pattern)
                A.replay(pattern;visit=(i,f)->f==images[i] || error("phase mismatch"))==last(images) ||
                    error("final mismatch")
                summary=(;kind="actual",n,counts)
                if pattern.boundary==:continuous
                    change=A.change_view(pattern)
                    old=A.settle(issued.old,change)
                    new=A.settle(issued.new,change)
                    timed=@timed A.observe!(memory,change,frame;menu=prior.available_actions)
                    h=memory.history
                    audited=recheck && recompute(h)
                    summary=merge(summary,(;old,new,audited,maintenance=timed.time,allocated=timed.bytes,
                        h.last.regions,h.last.active,h.last.candidates,h.last.frontier,
                        evaluated=length(h.last.comparisons),splits=length(h.last.splits),
                        corrections=count(a->!isnothing(a.correction),h.last.affected)))
                else
                    A.boundary!(memory)
                end
                println(out,JSON.json(summary))
                prior=value
                frame=last(images)
                issued=nothing
                rows+=command[1]!=0
            end
        finally
            close(stream)
        end
    end
    isnothing(issued) || error("unsettled forecast")
    rows
end

function main(files,output)
    mkdir(output)
    for path in files
        result=joinpath(output,basename(path))
        elapsed=@timed open(result,"w") do raw
            stream=GzipCompressorStream(raw)
            try
                replay_file(path,stream)
            finally
                close(stream)
            end
        end
        println(JSON.json((;file=basename(path),actions=elapsed.value,seconds=elapsed.time,bytes=elapsed.bytes,
            compile=elapsed.compile_time,source=bytes2hex(open(sha256,path)),output=bytes2hex(open(sha256,result)))))
        flush(stdout)
        GC.gc()
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && main(ARGS[2:end],first(ARGS))

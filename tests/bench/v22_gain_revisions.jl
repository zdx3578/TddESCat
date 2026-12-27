# Replay the ordered source series exported by v22_pair_capture.jl. The
# two arms see the same definitions. Neither arm is allowed to supply
# the expected output or reuse the other's revision slots.
include(abspath(ARGS[1],"julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
const E=Effects
include(abspath(ARGS[1],"tests/bench/v22_test_kernel.jl"))

# Replay either the prior incremental program or its deferred projection.
# Both use the ordinary host, wire, server and original source labels.
const deferred=Ref(true)
const transport=Ref(false)
function E.gain_revision!(learning::E.QuotientLearning,scope,samples,groups,answers,columns,origins)
    invoke(E.gain_revision!,Tuple{Any,Any,Any,Any,Any,Any,Any},
        learning,scope,samples,groups,answers,columns,origins;defer=deferred[],transport=transport[])
end

function questions(file)
    labels=Dict{String,UInt}()
    map(readlines(file)) do line
        f=split(line)
        id=get!(labels,String(f[1]),UInt(length(labels)+1))
        scope=(id,:audit,:observed,0)
        n,count,width=parse.(Int,f[2:4])
        args=parse.(Int,f[5:end-n])
        @assert length(args)==(width+2)*n+count
        groups=args[1:n]
        answers=args[n+1:2n]
        aliases=args[2n+1:2n+count]
        @assert sort!(unique(aliases))==collect(1:width)
        cols=collect.(eachcol(reshape(args[2n+count+1:end],n,width)))
        columns=cols[aliases]
        samples=[(;before="prefix-"*e,event=String(e)) for e in f[end-n+1:end]]
        scores=[sum(groups[i]==groups[j] && answers[i]!=answers[j] && col[i]!=col[j]
            for i in 1:n for j in 1:i-1) for col in cols]
        expected=findall(==(maximum(scores)),scores[aliases])
        (;scope,groups,columns,answers,samples,expected)
    end
end

function measure(worker,queries,mode)
    incremental=mode!="full"
    deferred[]=mode in ("deferred","extension")
    transport[]=mode=="extension"
    empty!(worker.gain_windows)
    start=(worker.sent,worker.received,worker.traffic[E.action_number("gain_select")][4])
    counters=E.QuotientLearning(worker)
    GC.gc()
    measured=@timed for q in queries
        scope=incremental ? q.scope : nothing
        winners=E.separating_reads(counters,q.groups,q.columns,q.answers;scope,samples=q.samples)
        @assert winners==q.expected
    end
    delta=get(counters.counts,:gain_revision_requests,0)
    carried=get(counters.counts,:gain_revision_carried,0)
    @assert counters.counts[:gain_requests]+carried==length(queries)
    @assert incremental ? delta>0 : delta==0
    traffic=worker.traffic[E.action_number("gain_select")]
    work=counters.counts
    println(join((mode,length(queries),delta,
        round(Int,measured.time*1e9),measured.bytes,traffic[4]-start[3],worker.sent-start[1],
        worker.received-start[2],get(work,:gain_revision_added,0),get(work,:gain_revision_removed,0),
        get(work,:gain_revision_full,0),get(work,:gain_revision_prefixes,0),work[:gain_ties],
        get(work,:gain_row_visits,0),get(work,:gain_pair_tests,0),get(work,:gain_pair_comparisons,0),
        get(work,:gain_revision_deferred,0),get(work,:gain_revision_restored,0),
        get(work,:gain_revision_unmaterialized,0),get(work,:gain_revision_positions,0),carried,
        get(work,:gain_extension_visits,0),get(work,:gain_extension_suffix,0)),' '))
end

# Emit the realised slot, paid source revision and exact answer outside
# the timed trials. Track payments via the live transport counter.
function audit_revisions(worker,queries,mode,file)
    deferred[]=true
    transport[]=mode=="extension"
    empty!(worker.gain_windows)
    counters=E.QuotientLearning(worker)
    slot=E.action_number("gain_select")
    ispath(file) && error("Existing revision audit")
    open(file,"w") do io
        for (i,q) in pairs(queries)
            before=worker.traffic[slot][1]
            winners=E.separating_reads(counters,q.groups,q.columns,q.answers;scope=q.scope,samples=q.samples)
            @assert winners==q.expected
            state=worker.gain_windows[q.scope]
            paid=worker.traffic[slot][1]-before
            println(io,join((i,paid,state.slot,state.revision,length(state.events),state.extension,
                             state.best,winners...),' '))
        end
    end
end

rounds=parse(Int,ARGS[4])
@assert rounds>0
function compare_gain(worker,queries,path)
    rows=questions(queries)
    @assert !isempty(rows)
    for r in 0:rounds
        pair=length(ARGS)>4 && ARGS[5]=="--extension" ? ("deferred","extension") :
             length(ARGS)>4 && ARGS[5]=="--deferred" ? ("revision","deferred") : ("full","deferred")
        for mode in (iseven(r) ? pair : reverse(pair))
            measure(worker,rows,mode)
        end
    end
    if !isnothing(path)
        audit_revisions(worker,rows,"deferred",path*".deferred")
        audit_revisions(worker,rows,"extension",path*".extension")
    end
end
with_test_kernel(ARGS[2]) do worker
    if length(ARGS)==6 && ARGS[5]=="--extension"
        for batch in readlines(ARGS[3])
            compare_gain(worker,joinpath(ARGS[6],batch*".rows"),joinpath(ARGS[6],batch))
        end
    else
        compare_gain(worker,ARGS[3],nothing)
    end
end

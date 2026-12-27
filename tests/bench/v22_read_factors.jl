# The input is the complete audited panel, never chosen by reuse count.
include(joinpath(@__DIR__,"v22_read_replay.jl"))

# This is the pre-sharing consumer. Keep its logical charges and trace
# separate from any lookup and from the independent full replay above.
function direct!(plan,r,work,numbered)
    pass=plan.pass
    q=pass.trace ? merge(plan.base,(;rows=collect.(r.input.cuts))) : plan.base
    input=numbered ? (;cuts=r.input.cuts,costs=q.costs,reads=q.resources,prices=q.prices) :
                     merge(r.input,(;costs=q.costs))
    limit=work.remaining
    result=T.run_read_generator(q,input,pass.rules,limit,pass.trace)
    work.remaining-=result.states
    work.used+=result.states
    if numbered
        T.charge_read_search!(pass.counters,result)
    else
        for name in T.READ_WORK_FIELDS
            k=string(name)
            pass.counters[k]=get(pass.counters,k,0)+getproperty(result,name)
        end
    end
    pass.trace && push!(pass.records,(;plan.number,q,limit,result))
    return result.selected
end

function panels(source)
    items,n=load_panel(source;identified=true)
    groups=Vector{NamedTuple}[]
    seen=Set()
    for r in items
        if isempty(groups) || r.event!=last(last(groups)).event
            r.event in seen && error("Discontiguous consumer")
            push!(groups,NamedTuple[])
            push!(seen,r.event)
        end
        first=isempty(last(groups))
        first || (last(last(groups)).program==r.program && last(last(groups)).trace==r.trace) ||
            error("Program changed in one transaction")
        push!(last(groups),r)
    end
    return groups,n
end

function exercise(group,mode,measure)
    sharing=mode==:factored
    head=first(group)
    pass=T.ReadGenerationPass(head.program;trace=head.trace)
    plan=nothing
    answers=NamedTuple[]
    for r in group
        if isnothing(plan) || plan.number!=r.position
            r.position==pass.questions+1 && isempty(r.q.rows) || error("Missing preceding request")
            plan=T.prepare_generation_pass(pass,r.input.reads,r.q.costs)
        end
        work=T.DiscoveryWork(r.child_limit)
        selected=sharing ? T.generated_read_cover!(plan,r.input.cuts,work) :
                           direct!(plan,r,work,mode==:numbered)
        isnothing(selected) && error("Lost an answer")
        if !measure
            push!(answers,(;selected,work.used,work.remaining))
        end
    end
    bill=sharing && !isempty(pass.reused) ? T.read_factorization(pass) :
        (;rounds=length(group),reused=Tuple{Int,Int}[],executed=pass.counters)
    return (;bill,pass.questions,pass.counters,pass.records,answers)
end

function batch(groups,mode)
    rounds=executed=states=reads=charged=0
    for group in groups
        r=exercise(group,mode,true)
        rounds+=r.bill.rounds
        executed+=r.bill.rounds-length(r.bill.reused)
        states+=r.bill.executed["states"]
        reads+=r.bill.executed["reads"]
        charged+=r.counters["states"]
    end
    return (;rounds,executed,states,reads,charged)
end

function compare_work(source,out)
    ispath(out) && error("Existing factorization result")
    groups,uses=panels(source)
    receipts=NamedTuple[]
    for g in groups
        independent=exercise(g,:direct,false)
        independent==exercise(g,:numbered,false) || error("Changed resource bill")
        factored=exercise(g,:factored,false)
        merge(independent,(;bill=factored.bill))==factored || error("Changed trace or budget")
        firsts=Dict()
        expansion=Tuple{Int,Int}[]
        for (i,r) in pairs(g)
            j=get!(firsts,(r.q,r.child_limit),i)
            i==j || push!(expansion,(i,j))
        end
        expansion==factored.bill.reused || error("Incomplete or crossed factorization")
        push!(receipts,(;first(g).event,factored.questions,factored.bill,
            replies=T.semantic_hash(factored.answers),traces=T.semantic_hash(factored.records)))
    end
    modes=(:direct,:numbered,:factored)
    bills=Dict(mode=>batch(groups,mode) for mode in modes)
    rows=NamedTuple[]
    for trial in 1:12
        # Balance all six orders twice.
        start=mod1(trial,3)
        for offset in (isodd(trial) ? (0,1,2) : (0,2,1))
            mode=modes[mod1(start+offset,3)]
            GC.gc(false)
            m=@timed batch(groups,mode)
            m.value==bills[mode] || error("Inconsistent execution")
            push!(rows,(;trial,mode,m.time,m.bytes,m.gctime,m.compile_time))
        end
    end
    summary=map(modes) do mode
        runs=filter(r->r.mode==mode,rows)
        (;mode,bills[mode]...,seconds=median(r.time for r in runs),bytes=median(r.bytes for r in runs))
    end
    println(basename(source)," ",uses," ",summary)
    flush(stdout)
    T.atomic_json(out,(;input=T.content_hash(read(source)),uses,receipts,summary,rows))
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    for i in 1:2:length(ARGS)
        compare_work(ARGS[i],ARGS[i+1])
    end
end

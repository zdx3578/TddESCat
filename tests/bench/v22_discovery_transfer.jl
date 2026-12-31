module TransferAudit
using TddESCat
const T=TddESCat
const D=T.FactorUses.FiniteDiscovery

# Changes in cost are observations. Erase exactly those counters when
# checking all other fields, including the full minimal solution list.
function compare(a,b)
    a.certificate.charged<=b.certificate.charged || error("Expanded search")
    normalized=merge(a.certificate,(;b.certificate.charged,b.certificate.checks))
    merge(a,(;certificate=normalized))==b || error("Changed behavior or ownership")
end

function costs(t)
    (;wall_ns=round(Int,t.time*1e9),gc_ns=round(Int,t.gctime*1e9),allocated=t.bytes,
      compile_ns=round(Int,t.compile_time*1e9))
end

function tick!(history,r,epoch)
    batch=r["batch"]
    game=r["game"]
    parent=string(batch,"/",game,"/",r["segment"])
    blocks=[D.Edit[Tuple(Int.(edit)) for edit in block] for block in r["blocks"]]
    roots=r["source_origins"]
    frame=reduce(vcat,[permutedims(Int.(row)) for row in r["frame"]])
    extent=Tuple(Int.(r["extent"]))
    newest=D.latest(history)
    active=D.selected(history,blocks;parent,roots,epoch)
    previous=D.predecessor(history,active)
    function issue(method)
        D.propose(blocks;parent,roots,epoch,method,frame,extent)
    end
    lock()=D.freeze!(history,blocks;parent,roots,epoch,frame,extent)
    # Alternate execution order within the same publicly visible prefix.
    started=time_ns()
    a=isodd(epoch) ? lock() : issue(nothing)
    middle=time_ns()
    b=isodd(epoch) ? issue(nothing) : lock()
    last=time_ns()
    packet,ordinary=isodd(epoch) ? (a,b) : (b,a)
    generated_ns,ordinary_ns=isodd(epoch) ? (middle-started,last-middle) : (last-middle,middle-started)
    compare(packet.answer,ordinary.answer)
    prior=nothing
    repeated=nothing
    disabled=nothing
    blocked=nothing
    if !isnothing(active)
        if active.seal!=newest.seal
            blocked=issue(newest)
            blocked.state=="overlap" && blocked.answer==ordinary.answer &&
                active.seal in newest.lineage && packet.used==active.seal && packet.state=="bound" ||
                error("Rechecked method was not independently eligible")
        end
        root=first(m for m in history.methods if m.seal in active.lineage || m.seal==active.seal)
        disabled=D.propose(blocks;parent,roots,epoch,method=active,frame,extent,invalid=[root.seal])
        disabled.answer==ordinary.answer || error("An invalid descendant survived")
        if !isnothing(previous)
            prior=issue(previous)
            compare(prior.answer,ordinary.answer)
            unmodified=D.without_upgrade(active)
            if !isnothing(unmodified)
                repeated=issue(unmodified)
                compare(repeated.answer,ordinary.answer)
            end
        end
    end
    controlled=time_ns()
    samples=NamedTuple[]
    if !isnothing(packet.usage) && packet.usage.calls>0
        # The reruns do not touch the training owner. Measure both pure
        # candidate generators in both orders on this identical input.
        for swap in (false,true,true,false)
            timed_a=@timed issue(swap ? active : nothing)
            timed_b=@timed issue(swap ? nothing : active)
            baseline,derived=swap ? (timed_b,timed_a) : (timed_a,timed_b)
            baseline.value==ordinary && derived.value==packet || error("Unstable issue")
            timing=(;baseline=costs(baseline),derived=costs(derived))
            if !isnothing(repeated)
                old=previous
                step_a=@timed issue(swap ? old : unmodified)
                step_b=@timed issue(swap ? unmodified : old)
                first_pass,repetition=swap ? (step_a,step_b) : (step_b,step_a)
                first_pass.value==prior && repetition.value==repeated || error("Unstable predecessor")
                timing=(;timing...,previous=costs(first_pass),repeated=costs(repetition))
            end
            push!(samples,timing)
        end
    end
    sampled=time_ns()
    # The next receipt enters only after every counterfactual is sealed.
    actual=D.Edit[Tuple(Int.(edit)) for edit in r["actual"]]
    result=D.receive!(history,packet,actual,r["origin"];independent=r["first"] && r["unseen"])
    closed=time_ns()
    elapsed=(;generated_ns,ordinary_ns,controls_ns=controlled-last,settle_ns=closed-sampled,
        samples_ns=sampled-controlled,samples)
    (;id=(batch,game,r["tick"]),packet,ordinary=ordinary.seal,
        previous=isnothing(prior) ? nothing : prior.seal,
        repeated=isnothing(repeated) ? nothing : repeated.seal,
        blocked=isnothing(blocked) ? nothing : blocked.seal,
        retired=isnothing(disabled) ? nothing : disabled.seal,result,elapsed)
end

function run(source,out,mode="typed")
    mode in ("typed","--latest-only","--parent-rebind","--parent-only","--legacy") ||
        error("Unknown method mode")
    history=D.MethodHistory(;refine=mode!="--legacy",typed=mode in ("typed","--latest-only"),
        reconsider=mode in ("typed","--parent-rebind"))
    seen=Set{Tuple{Int,String,Int}}()
    open(out,"w") do stream
        for (epoch,line) in enumerate(eachline(source))
            row=tick!(history,T.parse_json(line),epoch)
            row.id in seen && error("Repeated source")
            push!(seen,row.id)
            println(stream,T.JSON.json(row))
            if !isnothing(row.result.learned)
                println((;row.id,epoch,program=row.result.learned.program))
            end
        end
    end
    println((;rows=length(seen),lessons=length(history.lessons),methods=length(history.methods)))
end
run(ARGS...)
end

# Repeat the four earlier teaching/eligibility controls, in issue order.
# Each owner learns only from its own signed receipt. No ablation shares
# arithmetic tables or has access to a receipt during search.
module ScreenedTransfer
using TddESCat
const T=TddESCat
const D=T.FactorUses.FiniteDiscovery
const SCREENED=(false,true,true,false)

function costs(measured)
    (;wall_ns=round(Int,measured.time*1e9),gc_ns=round(Int,measured.gctime*1e9),
        compile_ns=round(Int,measured.compile_time*1e9),allocated=measured.bytes)
end

function projection(packet,method)
    usage=packet.usage
    (isnothing(usage) || !hasproperty(usage,:projection) || usage.projection.minimum==0) &&
        return nothing
    engine=D.accelerator(method.program)
    D.bounds!(engine,packet.counts,packet.answer.certificate.orders)===engine ||
        error("Unbound arithmetic replay")
    observed=D.screened_bound(engine.coupling.rule,engine.rows,engine.word)
    reference=D.derived_bound(engine.coupling.rule,engine.rows,engine.word)
    all(k->observed[k]==reference[k]==usage.projection[k],keys(reference)) ||
        error("Different bound, edge count or applicability")
    observed
end

function event!(histories,r,epoch)
    batch,game,tick=r["batch"],r["game"],r["tick"]
    parent=string(batch,"/",game,"/",r["segment"])
    blocks=[D.Edit[Tuple(Int.(e)) for e in block] for block in r["blocks"]]
    frame=reduce(vcat,[permutedims(Int.(row)) for row in r["frame"]])
    scope=(;parent,roots=r["source_origins"],epoch,frame,extent=Tuple(Int.(r["extent"])))
    order=isodd(epoch) ? (1,2,3,4) : (2,1,4,3)
    packets=Vector{NamedTuple}(undef,4)
    issue=similar(packets)
    settlement=similar(packets)
    for i in order
        attempt=@timed D.freeze!(histories[i],blocks;scope...,screened=SCREENED[i])
        packets[i]=attempt.value
        issue[i]=costs(attempt)
    end
    packet=first(packets)
    allequal(packets) || error("Signed issue changed")
    # Independent checks are costed outside the issue and training paths.
    history=first(histories)
    active=D.selected(history,blocks;scope.parent,scope.roots,epoch)
    withdrawn=nothing
    retired=nothing
    if !isnothing(active)
        root=first(m for m in history.methods if m.seal in active.lineage || m.seal==active.seal)
        disabled=@timed D.propose(blocks;scope...,method=active,invalid=[root.seal],screened=true)
        isnothing(disabled.value.used) || error("Revoked method still used")
        withdrawn=costs(disabled)
        retired=disabled.value.seal
    end
    inspected=@timed projection(packet,active)
    actual=D.Edit[Tuple(Int.(e)) for e in r["actual"]]
    independent=r["first"] && r["unseen"]
    results=similar(packets)
    for i in order
        result=@timed D.receive!(histories[i],packets[i],actual,r["origin"];independent)
        results[i]=result.value
        settlement[i]=costs(result)
    end
    allequal(results) || error("Changed evidence or learning")
    (;id=(batch,game,tick),packet,result=first(results),retired,projection=inspected.value,
        costs=(;order,issue,settlement,withdrawn,inspection=costs(inspected)))
end

function run(source,path)
    open(path,"w") do io
        for name in ("parent_only","latest_only","parent_rebind","active")
            typed=name in ("latest_only","active")
            reconsider=name in ("parent_rebind","active")
            histories=[D.MethodHistory(;typed,reconsider) for _ in SCREENED]
            for (epoch,line) in enumerate(eachline(source))
                row=event!(histories,T.parse_json(line),epoch)
                println(io,T.JSON.json((;name,row...)))
            end
            flush(io)
            println((;name,completed=first(histories).through))
        end
    end
end

run(ARGS...)
end

# Read-search timing only. No image, confirmation, grant or game is selected here.
include(joinpath(@__DIR__,"v22_read_factors.jl"))

function paired_material(spec,source)
    spec["mode"]=="shadow" && spec["panel_sha256"]==T.content_hash(read(source)) ||
        error("Changed transfer panel")
    groups,uses=panels(source)  # Recheck the answers and both independent hashes at every round.
    raw=T.read_json(source)
    parent=read_program(first(raw)["parent"])
    parent.definition==spec["parent"] && all(r->r["parent"]==first(raw)["parent"] &&
        r["child"]["definition"]==spec["child"],raw) || error("Mixed generator versions")
    expected=[(;game=t["game"],r) for t in spec["tasks"] for r in t["records"] if r["questions"]>0]
    length(groups)==length(expected) && uses==sum(e.r["questions"] for e in expected) ||
        error("Missing read requests")
    pairs=NamedTuple[]
    cursor=0
    for (group,e) in zip(groups,expected)
        head=first(group)
        (e.game,e.r["event"])==head.event && last(group).position==e.r["questions"] ||
            error("Changed event or positions")
        for j in 1:e.r["questions"]
            cursor+=1
            row=raw[cursor]
            row["order"]==e.r["order"] && row["position"]==j || error("Out of order read")
        end
        previous=NamedTuple[merge(r,(;program=parent,child_limit=r.parent_limit)) for r in group]
        a=exercise(previous,:factored,false)
        b=exercise(group,:factored,false)
        [r.selected for r in a.answers]==[r.selected for r in b.answers] ||
            error("Changed selected ports")
        for (arm,result) in (("parent",a),("child",b))
            approved=e.r["work"][arm]
            bill=result.bill.executed
            approved["rounds"]==result.bill.rounds-length(result.bill.reused) &&
                approved["states"]==bill["states"] &&
                approved["extensions"]==bill["created"]-bill["removed"] ||
                error("Different computation for $(head.event)")
        end
        push!(pairs,(;game=e.game,parent=previous,child=group))
    end
    return pairs,uses
end

function measured_work(groups)
    rounds=executed=states=extensions=probes=reads=0
    for g in groups
        bill=exercise(g,:factored,true).bill
        rounds+=bill.rounds
        executed+=bill.rounds-length(bill.reused)
        counts=bill.executed
        states+=counts["states"]
        extensions+=counts["created"]-counts["removed"]
        probes+=counts["probes"]
        reads+=counts["reads"]
    end
    return (;rounds,executed,states,extensions,probes,reads)
end

function paired_runs(pairs)
    games=unique(r.game for r in pairs)
    arms=(:parent,:child)
    targets=Dict((game,arm)=>[getproperty(p,arm) for p in pairs if p.game==game] for game in games for arm in arms)
    reference=Dict(k=>measured_work(g) for (k,g) in targets)
    times=NamedTuple[]
    for trial in 1:12
        for arm in (isodd(trial) ? arms : reverse(arms))
            GC.gc(false)
            for game in games
                groups=targets[(game,arm)]
                m=@timed measured_work(groups)
                m.value==reference[(game,arm)] || error("Inconsistent transfer workload")
                push!(times,(;trial,game,arm,m.time,m.bytes,m.gctime,m.compile_time))
            end
        end
    end
    summary=NamedTuple[]
    for arm in arms, group in [games; "total"]
        members=group=="total" ? games : [group]
        costs=[reference[(game,arm)] for game in members]
        rows=[row for row in times if row.game in members && row.arm==arm]
        elapsed=[sum(r.time for r in rows if r.trial==i) for i in 1:12]
        bytes=[sum(r.bytes for r in rows if r.trial==i) for i in 1:12]
        bill=Dict(string(k)=>sum(getproperty(c,k) for c in costs) for k in keys(first(costs)))
        push!(summary,(;group,arm,bill,seconds=median(elapsed),bytes=median(bytes)))
    end
    return (;summary,times)
end

function time_transfer(report,source,out)
    ispath(out) && error("Existing timing output")
    spec=T.read_json(report)
    pairs,uses=paired_material(spec,source)
    results=paired_runs(pairs)
    T.atomic_json(out,(;input=spec["panel_sha256"],report=T.content_hash(read(report)),uses,
        transactions=length(pairs),grant=spec["grant"],results...))
    println((;uses,transactions=length(pairs),peak_rss=Sys.maxrss()))
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && time_transfer(ARGS...)

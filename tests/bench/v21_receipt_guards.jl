# Reopen a fixed, confirmed prefix. No command or unobserved label is produced.
using Test,TddESCat
const T=TddESCat

function guard_windows(before,after)
    windows=NamedTuple[]
    old=last(before["frame"])
    for current in after["frame"]
        length(old)==length(current) && length.(old)==length.(current) || return nothing
        edits=Int[]
        for x in eachindex(first(current)),y in eachindex(current)
            a,b=old[y][x],current[y][x]
            a==b || append!(edits,(x-1,y-1,a,b))
        end
        size=(length(first(current)),length(current))
        push!(windows,(;alignment=:aligned,before_size=size,after_size=size,edits))
        old=current
    end
    return windows
end

function replayguards(raw,chain)
    groups=Dict{String,String}(chain["groups"])
    records=chain["records"]
    load(ref)=records[ref]
    results=NamedTuple[]
    ledger=Dict{String,String}()
    seen=Set{String}()
    active=Set{String}()
    next=1
    memory=T.RoleCoverMemory()
    old_memory=T.RoleCoverMemory()
    for i in 2:length(raw)
        row=raw[i]
        e=row["event"]
        n=e["sequence"]
        ref=e["event_id"]
        prior=raw[i-1]
        before=prior["event"]["event_id"]
        @test e["before_ref"]==before && prior["event"]["sequence"]+1==n
        while next<=length(chain["receipts"]) && chain["receipts"][next]["event"]["sequence"]<n
            item=chain["receipts"][next]
            @test item["before"]==ledger
            @test item["event"]["event_id"] in seen
            tx=T.stage_cover_revisions(load,ledger,item["ref"],item["event"],groups,Set(item["invalid"]);guard_memo=memory)
            @test tx.next==item["after"]
            ledger=tx.next
            next+=1
        end
        push!(seen,ref)
        e["action"]["id"]>0 && !row["isolated"] || continue
        inputs=filter(r->r["material"]["family"]=="numeric_guard" && haskey(r["material"],"receipt"),
            get(row["check"],"discovery_sources",[]))
        isempty(inputs) && continue
        target=only(inputs)
        @test target["material"]["event"]==ref && target["material"]["reads"]==[before]
        @test target["definition"]==T.response_digest(target["material"])
        pattern=(;boundary=:continuous,before,windows=guard_windows(prior["after"],row["after"]))
        # Historical revision studies have no committed ingestion pages.
        # When present, the real page must precede this request, including
        # after recovery. A later ledger cannot substitute for its parent.
        original=haskey(chain,"ingestion")
        invalid=Set{String}()
        if original
            start=chain["ingestion"][ref]
            @test start["ledger"]==ledger
            union!(invalid,start["invalid"])
        end
        function issue(lines;withdraw=String[],enabled=true,reader=load)
            graph=T.DependencyIndex()
            union!(graph.invalid,invalid,withdraw)
            check=Dict{String,Any}()
            guard=enabled ? (;load=reader,ledger=lines,game=e["version_refs"]["game"],sequence=n,deliveries=NamedTuple[]) : nothing
            price=@timed T.ingest_discovery_receipt!(check,Dict{Symbol,NamedTuple}(),pattern,graph,groups,ref,before,7;guard)
            origin=only(r for r in check["discovery_sources"] if r.material.family=="numeric_guard")
            @test T.parse_json(T.JSON.json(origin))==target
            @test haskey(graph.owners,T.method_owner("numeric_guard",origin.definition))
            return (;delivered=get(check,"receipt_guard",nothing),elapsed_ns=T.compression_ns(price),allocated=price.bytes)
        end
        function evaluate(enabled)
            Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>(enabled ? memory : old_memory)) do
                issue(ledger;enabled,reader=_ -> error("reopened a checked reader with unchanged evidence"))
            end
        end
        baseline=evaluate(false)
        trial=evaluate(true)
        if original
            reported=get(row["check"],"receipt_guard",nothing)
            @test isnothing(trial.delivered)==isnothing(reported)
            if !isnothing(reported)
                @test T.parse_json(T.JSON.json(Base.structdiff(trial.delivered,(elapsed_ns=0,allocated=0))))==
                    Dict(k=>v for (k,v) in reported if k ∉ ("elapsed_ns","allocated"))
            end
        end
        restored=nothing
        paired=NamedTuple[]
        omit=NamedTuple[]
        if !isnothing(trial.delivered)
            paid=trial.delivered
            # Alternate repeated pure receipt computations, with matching
            # private directories. They add no interventions or evidence.
            for i in 1:12
                for enabled in (isodd(i) ? (false,true) : (true,false))
                    cost=evaluate(enabled)
                    @test isnothing(cost.delivered)!=enabled
                    push!(paired,(;round=i,enabled,cost.elapsed_ns,cost.allocated))
                end
            end
            p=T.parse_json(ledger["fold/"*paid.claim])
            @test p["sequence"]<n
            @test isdisjoint(p["groups"],[groups[before],groups[ref]])
            @test groups[before]!=groups[ref]
            @test paid.target ∉ active
            push!(active,paid.target)
            priorparent=T.active_lineage(load,ledger,groups,invalid,e["version_refs"]["game"])
            # Revoke a live first-generation claim, the second-generation
            # program and its independent validation, one at a time.
            for uid in (first(priorparent.claims),paid.reader,paid.record)
                no=issue(ledger;withdraw=[uid])
                @test isnothing(no.delivered)
                push!(omit,(;uid,no...))
            end
            restored=issue(Dict{String,String}(T.parse_json(T.JSON.json(ledger))))
            @test Base.structdiff(restored.delivered,(elapsed_ns=0,allocated=0))==
                Base.structdiff(paid,(elapsed_ns=0,allocated=0))
        end
        push!(results,(;sequence=n,event=ref,target=target["definition"],baseline,trial,omit,paired,restored))
    end
    @test !isempty(active)
    return results
end

@testset "固定历史实收，逐代撤证并用同一负例重算" begin
    length(ARGS)==3 || error("Expected originals, ledger chain, new output")
    !ispath(ARGS[3]) || error("Refuse to overwrite a prior result")
    rows=replayguards(T.read_json(ARGS[1]),T.read_json(ARGS[2]))
    T.atomic_json(ARGS[3],rows)
end

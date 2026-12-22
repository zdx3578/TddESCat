# Re-evaluate eligibility at the exact original publication cut.
# The observations stay comparisons. Do not add to an installed ledger.
using TddESCat,Test
const T=TddESCat

function compare_windows(chain)
    ledger=Dict{String,String}()
    groups=Dict{String,String}(chain["groups"])
    load(ref)=chain["records"][ref]
    windows=NamedTuple[]
    for tx in chain["receipts"]
        @test ledger==tx["before"]
        invalid=Set{String}(tx["invalid"])
        record=load(tx["ref"])
        d=record["discovery"]
        lineage=T.active_lineage(load,ledger,groups,invalid,record["game"])
        @test T.same_lineage(d["generator"],lineage)
        live=T.modifier_state(lineage,ledger,invalid;version=d["modifier"]["version"])
        @test T.response_digest(live.active)==T.response_digest(d["modifier"]["active"])
        args=(d["menu"],lineage,live,ledger,invalid,T.revision_scope(record),record["cognition"]["open"])
        current=@timed T.modifier_search(args...;all_pending=true)
        paid=copy(d["modifier"])
        pop!(paid,"price")
        old=d["factors"]["version"]==1 ? T.modifier_search(args...) : current.value
        @test T.modifier_evidence(old)==T.modifier_evidence(paid)
        stage=T.stage_cover_revisions(load,ledger,tx["ref"],tx["event"],groups,invalid)
        @test stage.next==tx["after"]
        ledger=stage.next
        report=current.value
        calls=reduce(vcat,(c.calls for c in get(report,:candidates,()));init=NamedTuple[])
        executed=[(;c.modifier,v.cohort) for c in get(report,:candidates,()) for v in c.calls if v.reason==:eligible]
        @test allunique(executed)
        retained=get(report,:claim,nothing)==get(old,:claim,nothing)
        if retained && length(get(report,:candidates,()))<=1
            @test Set((m.modifier,m.cohort) for m in executed)==
                Set((m["modifier"],m["cohort"]) for m in d["factors"]["experiments"])
        end
        push!(windows,(;record=tx["ref"],sequence=record["source_sequence"],report,retained,
            count=length(calls),executed,elapsed_ns=T.compression_ns(current),allocated=current.bytes))
    end
    return windows
end

@testset "在原始交易前清点待验候选并逐次重建真实采用" begin
    length(ARGS)==2 && !ispath(ARGS[2]) || error("Expected ledger chain and new output")
    T.atomic_json(ARGS[2],compare_windows(T.read_json(ARGS[1])))
end

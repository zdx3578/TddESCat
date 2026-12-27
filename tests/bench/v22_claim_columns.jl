# Run against an archived source_semantics checkpoint. No write is made
# to the original run, including during comparison and local mutations.
using TddESCat,Test
const T=TddESCat

function compare!(observations,stage,store,owner,fast,full)
    GC.gc()
    a=@timed T.pack_cognition(owner;store,epoch=fast)
    b=@timed T.pack_cognition(owner;store,epoch=full,full_walk=true)
    @test a.value.root==b.value.root
    @test fast.types==full.types
    @test isequal(fast.nodes,full.nodes)
    @test fast.edges==full.edges
    @test fast.live==full.live
    @test fast.private_tables==full.private_tables
    @test fast.free==full.free
    @test fast.dirty==full.dirty
    @test length(fast.by_slot)==length(full.by_slot)
    @test all(i->fast.by_slot[i]===full.by_slot[i],fast.live)
    @test a.value.incremental.new_slots==b.value.incremental.new_slots
    @test a.value.incremental.changed_slots==b.value.incremental.changed_slots
    result=(;stage,slots=length(fast.live),changed=a.value.incremental.changed_slots,
        added=a.value.incremental.new_slots,fast=a.time,full=b.time,fast_bytes=a.bytes,full_bytes=b.bytes)
    @show result
    flush(stdout)
    push!(observations,result)
    empty!(fast.dirty)
    empty!(full.dirty)
end

function run(pub,num,dest)
    store=T.RunStore(pub)
    journal=T.store_path(store,"learning","cognitive-journal")
    j=only(filter(name->endswith(name,"c"*lpad(num,9,"0")*"-source_semantics.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,j))["manifest"]
    m=T.parse_json(String(T.read_blob(store,digest)))
    @show j digest
    @test m["changes"]["phase"]=="source_semantics"
    @test m["event"]*"-source_semantics.json"==j
    k=T.unpack_epoch_graph(store,m["graph"])["run"].state.knowledge
    mktempdir() do tmp
        scratch=T.RunStore(tmp)
        records=NamedTuple[]
        fast,full=T.CognitiveEpoch(),T.CognitiveEpoch()
        root=(;run=(;state=(;knowledge=k,)))
        compare!(records,"first",scratch,root,fast,full)
        compare!(records,"repeat",scratch,root,fast,full)
        @test last(records).changed==last(records).added==0
        tables=sort!(collect(fast.private_tables))
        entries=[fast.by_slot[s] for s in tables]
        counts=(;tables=length(entries),rows=sum(length,entries),answers=sum(s->length(fast.nodes[s][7]),tables))
        @show counts
        flush(stdout)
        picked=first((;table,key,claim) for table in entries for (key,claim) in table if
            claim.answers isa T.NumericHistory && claim.answers.shared &&
            !haskey(fast.objects,claim.answers) && !isnothing(get(claim,:numeric_cover,nothing)))
        (;table,key,claim)=picked
        answers=claim.answers
        old=copy(answers)
        event=first(keys(answers))
        delete!(answers,event)
        @test haskey(old,event)
        compare!(records,"withdraw",scratch,root,fast,full)
        @test last(records).changed>0
        table[key]=(;answers)
        compare!(records,"replace",scratch,(;root,alias=answers),fast,full)
        @test haskey(fast.objects,answers)
        @test last(records).changed>0
        table[key]=merge(claim,(;answers=old))
        compare!(records,"restore",scratch,root,fast,full)
        @test !haskey(fast.objects,answers)
        T.atomic_json(joinpath(dest,"comparison.json"),(;j,digest,counts,records))
    end
end

@testset "真实知识根的逐槽比较和单条证据撤回" begin
    run(ARGS...)
end

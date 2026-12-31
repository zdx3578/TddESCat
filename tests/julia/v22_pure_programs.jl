module ProgramTests
using Test,TddESCat
const T=TddESCat
const P=T.PurePrograms
const G=T.GeneratedReads

function observed(flags,consumer)
    view=(;domain=(1,length(flags)),phase="receipt",complete=true,headers=[3],
        roles=[1],inputs=[BitVector(flags)])
    T.relation_example(view,2,consumer=="agreement" ? flags : .!flags)
end

function execute(proof,inputs,origin;domain=nothing)
    P.apply(proof,inputs;phase=proof.body.phase,origin,roots=["support"],
        roles=[p.role for p in proof.body.ports],build="test",domain)
end

function word_proofs(cases,flags,origin)
    for consumer in ("agreement","changed")
        seed=observed(flags,consumer)
        result=P.repair([seed],consumer)
        @test result.status=="closed" && !result.authority
        @test any(s->s.report.status=="refuted",result.history)
        final=last(result.history).count
        for stage in result.history
            (;graph,proof,report)=stage
            @test P.restore(proof)==graph
            @test T.execute_relation(graph,seed.view,seed.output)==seed.truth
            evaluation=execute(proof,seed.view.inputs,origin;domain=seed.view.domain)
            @test evaluation.status=="checked" && !evaluation.authority && evaluation.value==seed.truth
            if report.status=="refuted"
                @test length(report.bad)==2 && stage.count<final
                @test all(c->length(c.word)>1 || c.value==c.goal,report.canonical)
            else
                @test isnothing(report.bad) && all(c->c.goal==c.value,report.canonical)
            end
            push!(cases,(;kind="projection",stage,origin,inputs=seed.view.inputs,
                domain=seed.view.domain,evaluation))
        end
    end
end

function keys(cases)
    read(i)=T.Call("read",T.Slot(i))
    join(a,b)=T.Call("join",a,b)
    term=join(join(T.Slot(0),read(1)),read(1))
    f=T.method_functor(term,3)
    proof=P.revision(f)
    @test proof.status=="verified" && P.restore(proof)==f.nodes
    @test count(r->length(r)==2,proof.uses)==1 && isempty(proof.reads[3])
    for (i,inputs) in enumerate(([2,3,5],[5,8,9],[5,8,3]))
        origin=string("revision/",i)
        evaluation=execute(proof,inputs,origin)
        @test evaluation.value==T.revision_key(f,inputs)
        for scheme in T.REVISION_SCHEMES
            @test evaluation.value==T.revision_value(term,inputs,scheme).value
        end
        push!(cases,(;kind="revision",inputs,origin,evaluation,proof,source=f))
    end
    @test execute(proof,[1,2,3],"a").application!=execute(proof,[1,2,3],"b").application
    @test execute(proof,[1,2,3],"a").application==execute(proof,[1,2,4],"a").application
    @test execute(proof,[1,-1,4],"a").obligation=="visibility"
    args=(;phase="before",origin="new",roots=["support"],roles=[0,1,2],build="test")
    @test P.apply(proof,[2,3,4];args...,invalid=["support"]).obligation=="withdrawn"
    @test P.apply(proof,[2,3,4];args...,roles=[1,0,2]).obligation=="roles"
    @test P.apply(proof,[2,3,4];args...,phase="receipt").obligation=="phase"
    broken=deepcopy(proof)
    pop!(broken.uses[3])
    @test P.apply(broken,[2,3,4];args...).obligation=="certificate"
    body=proof.body
    for (change,role) in (((;effect="dispatch"),"effect"),((;op="unregistered"),"semantics"),
            ((;args=[1,99]),"dependency"),((;port=2),"type"))
        nodes=NamedTuple[body.nodes...]
        nodes[end]=merge(nodes[end],change)
        @test P.certify(merge(body,(;nodes))).obligation==role
    end
end

function binary(cases)
    input(i,m)=(;symbol="input//$m/0",port=i,args=Int[])
    call(symbol,args...)=(;symbol,port=0,args=Int[args...])
    for (a,b) in ((3,3),(1,2),(0,3)), (n,m) in ((1,4),(4,1),(2,3))
        inputs=[BitVector(isodd(i+k) for i in 1:prod(T.relation_size((n,m),mask)))
                for (k,mask) in enumerate((a,b))]
        view=(;domain=(n,m),phase="before",complete=true,headers=[a,b],roles=[8,4],inputs)
        wire=[input(1,a),input(2,b),call("meet/$a.$b/3/0",1,2),
            call("union/3.3/3/0",3,3),call("difference/3.3/3/0",4,3)]
        proof=P.relation(wire,view,3)
        @test proof.status=="verified" && length(proof.uses[3])==3
        @test P.challenge(proof,"agreement").obligation=="transition"
        origin=string("binary/",length(cases)+1)
        evaluation=execute(proof,inputs,origin;domain=view.domain)
        @test evaluation.value==T.execute_relation(wire,view,3)
        push!(cases,(;kind="binary",proof,origin,inputs,domain=view.domain,evaluation,wire))
        @test P.relation([call("unknown")],view,3).obligation=="semantics"
        @test execute(proof,inputs,origin;domain=(6,6)).obligation=="domain"
    end
end


function permissions(cases)
    valid=last(filter(c->c.kind=="projection" && c.stage.report.status=="closed" &&
        c.stage.report.consumer=="agreement",cases))
    proof=valid.stage.proof
    universe=collect(1:3)
    # These are actual permission intersections. Pairwise agreement can
    # hold while the intersection of all input sets is empty.
    for masks in Iterators.product(ntuple(_->1:7,3)...)
        rows=[Set(v for v in universe if !iszero(mask & 1<<(v-1))) for mask in masks]
        expected=T.common_choices(rows,collect(eachindex(rows)))
        bits=BitVector(v in row for v in universe for row in rows)
        answer=P.run(proof.body,[bits],(length(rows),length(universe)))
        @test Set(universe[answer])==expected
    end
end

function partitions()
    blocks=[G.Fiber([1,3,4],[6]),G.Fiber([2,5,6],[7])]
    view=Dict(3=>8,4=>8,5=>8)
    groups=G.refine(blocks,view)
    @test length(P.refinement(blocks,view,groups).pairs)==4
    @test length(P.refinement(blocks,view,reverse(groups)).pairs)==4
    @test_throws ErrorException P.refinement(blocks,merge(view,Dict(0=>1)),groups)
    broken=deepcopy(groups)
    broken[1].answers[1]=4
    @test_throws ErrorException P.refinement(blocks,view,broken)
    lost=deepcopy(groups)
    pop!(last(lost).sites)
    @test_throws ArgumentError P.refinement(blocks,view,lost)
    split=[G.Fiber([i],copy(g.answers)) for g in groups for i in g.sites]
    @test_throws ErrorException P.refinement(blocks,view,split)
    for bits in 0:63
        extra=Dict(i=>1 for i in 1:6 if !iszero(bits & 1<<(i-1)))
        a=P.refinement(groups,extra,G.refine(groups,extra))
        b=P.refinement(reverse(groups),extra,G.refine(reverse(groups),extra))
        @test T.NativeActionCategory.labels(a.indices)==T.NativeActionCategory.labels(b.indices)
    end
end

include("v22_pure_contracts.jl")

@testset "统一纯程序、逆向前提、二次使用及最短反例" begin
    cases=NamedTuple[]
    word_proofs(cases,[isodd(i) for i in 1:9],"finite")
    permissions(cases)
    keys(cases)
    binary(cases)
    partitions()
    contract_tests(cases)
    if length(ARGS)==2
        open(last(ARGS)) do stream
            while !eof(stream)
                batch=ltoh(read(stream,Int32))
                game=String(read(stream,4))
                serial=ltoh(read(stream,Int32))
                frames=[read!(stream,Vector{UInt8}(undef,64*64)) for _ in 1:2]
                flags=frames[1].==frames[2]
                allequal(flags) && continue
                word_proofs(cases,flags,string(batch,"/",game,"/",serial))
                break
            end
        end
        @test count(c->c.kind=="projection" && c.origin!="finite",cases)>0
    end
    if !isempty(ARGS)
        open(first(ARGS),"w") do io
            for row in cases
                println(io,T.JSON.json(row))
            end
        end
    end
end
end

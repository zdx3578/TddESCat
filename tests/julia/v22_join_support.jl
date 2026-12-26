module NativeJoinTests
using TddESCat,Test,Random
const T=TddESCat
const N=T.NativeActionCategory

function sample()
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"distinct-pullback",
        "sorts"=>[Dict{String,Any}("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    cols=fill(("Integer","before"),3)
    a,b=[T.relation_atom!(sig,name,cols) for name in ("left","right")]
    term=T.relation_join!(sig,a,b;shared=[(1,0)],output=[0,4]).term
    e=T.RelationEvaluation(T.RelationScope("game","before","owner","graph","before"),
        Dict("left-source"=>1,"right-source"=>2,"before"=>3),4)
    left=[(1,7,10),(1,7,11),(2,9,12)]
    right=[(7,4,13),(7,4,14),(7,4,15),(8,5,16)]
    for (name,rows) in (("left",left),("right",right))
        T.observe_relation!(e,name,cols,rows;event_reads=[name*"-source"],domain_complete=true)
    end
    run=T.relation_execution(term,e,sig;slots=["SceneBefore"])
    result=T.advance_relation_execution!(run,e,1)
    while result.status==:incomplete
        result=T.advance_relation_execution!(run,e,1)
    end
    @test collect(keys(result.table.rows))==[(1,4)]
    witness=e.witnesses[only(values(result.table.rows))]
    @test witness["kind"]=="or"
    paths=[e.witnesses[p] for p in witness["parents"]]
    @test length(paths)==6
    @test all(p->length(p["parents"])==2,paths)
    @test all(p->sort([only(e.witnesses[k]["event_reads"]) for k in p["parents"]])==
        ["left-source","right-source"],paths)
    result.table.rows
end
reference=sample()
N.with_backend(N.contract()) do
    @testset "有限拉回的原行与来源" begin
        worker=N.CHANNEL[]
        traffic()=T.AdjacentEffects.operation_traffic(worker.kernel)
        pulls()=sum(r.requests for r in traffic() if r.operation=="join_support";init=0)
        start=pulls()
        @test reference==sample()
        @test pulls()-start==1
        rng=MersenneTwister(579)
        for _ in 1:160
            left=rand(rng,1:15,rand(rng,1:42));right=rand(rng,5:24,rand(rng,1:41))
            inputs=[[(x,i)=>string(i) for (i,x) in enumerate(v)] for v in (left,right)]
            f=T.RelationProductFrontier(inputs,[1,1],Dict(),Dict(),1,1,1,false)
            for (i,x) in enumerate(right)
                push!(get!(Vector{Int},f.right_index,(x,)),i)
            end
            T.restrict_join_support!(worker,f,(row,side)->(first(row),))
            @test [(i,j) for (i,x) in enumerate(left) for j in get(f.right_index,(x,),())]==
                [(i,j) for (i,x) in enumerate(left) for (j,y) in enumerate(right) if x==y]
        end
        @test pulls()-start==161
        totals=traffic()
        @test sum(r.requests for r in totals)==worker.kernel.sequence
        @test sum(r.sent for r in totals)==worker.kernel.sent
        @test sum(r.received for r in totals)==worker.kernel.received
        @test all(r->r.wall_ns>0,totals)
    end
end
end

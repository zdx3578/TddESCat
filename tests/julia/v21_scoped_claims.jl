using TddESCat, Test

@testset "逐用途派发只冻结真正读取的证明，保留同题多用途" begin
    T=TddESCat
    action=Dict("id"=>6,"x"=>5,"y"=>12)
    paths=[(definition="d",question="p",evidence="other"),(definition="absent",question="p",evidence="unused")]
    q=(query_ref="q",definition="rule",definition_version="v",qualification="qualification",
        action,window=:final,phase=-1,port=1,semantics=:sufficient,
        qualification_origin=(question="p",evidence="main",ancestor_evidence=paths),output_reads=[(definition="d",)])
    control=(scope="target",grant=(event="old",),ports=[(query="q",)])
    c=(question="one",queries=["q"],source=:effect_discrimination,control_use=control)
    a=(question="one",query_ref="q",kind=:effect)
    m=(query="q",definition="d",question="p",proof="main",methods=["method"])
    uses=T.freeze_scoped_uses([q,q],[c],[a],[m])
    @test uses.services==[(reader="one",roles=["service","accompanying","experiment","control"],target="target",queries=1)]
    @test length(uses.constructed)==9
    @test Set(r.proof for r in uses.constructed)==Set(["main","other"])
    @test allunique(r.id for r in uses.constructed)
    @test only(filter(r->r.purpose=="method_evaluation",uses.constructed)).proof=="main"
    @test all(r->(r.purpose=="control")==!isnothing(r.target),uses.constructed)
    @test T.freeze_scoped_uses([q],[c],[a,a],[m,m])==uses
    @test_throws ErrorException T.freeze_scoped_uses([q],[],[a],[])
    @test_throws ErrorException T.freeze_scoped_uses([q],[c,c],[a],[])
    large=(question="many",source=:experiment,queries=string.(1:20000))
    compact=T.freeze_scoped_uses([], [large],[],[])
    @test isempty(compact.constructed) && only(compact.services).queries==20000
    @test sizeof(T.JSON.json(compact))<200
    dispatch=Dict{String,Any}("scoped_uses"=>uses,"scoped_use_version"=>1)
    ticket=T.receipt_dispatch_inputs(dispatch,"hash","before",nothing,
        (;action,source=:effect_discrimination,question="one",control=true))
    @test ticket.decision_record==dispatch
end

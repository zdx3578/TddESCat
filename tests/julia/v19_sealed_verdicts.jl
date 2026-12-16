using Test,TddESCat
@testset "封存声明恢复逐条判决，不混淆模板与世界证据" begin
    T=TddESCat
    n=T.EFFECT_DECLARATIONS_CHUNK_ROWS+1
    digest=T.content_hash("decision")
    view=(;format="sealed-effect-coverage/v1",decision_sha256=digest,count=n)
    make(i)=(definition="rule-$i",channel="count",context="scope",qualification="proof-$i",query_ref=T.content_hash(string(i)),
        definition_version="v",semantic_digest="semantic",actual=0,raw_value=0,raw_effect=true,observable=true,
        observation_reason=:observed,applicability=:applicable,agreement=:supported,status=:supported,independent=iseven(i),
        joint_status=:established,phase=-1,window=:final,event="result")
    checks=[make(i) for i in 1:n]
    table=T.pack_effect_verdicts(checks,view)
    @test length(table.templates)==2 && table.count==n
    @test T.pack_effect_verdicts(checks,nothing)===checks
    mixed=NamedTuple[checks...]
    mixed[end]=merge(mixed[end],(joint_row=[1,2],))
    @test T.pack_effect_verdicts(mixed,view)===mixed
    wire=T.parse_json(T.JSON.json((;coverage=(queries=view,),event_ref="result",effect_query_checks=table)))
    original=T.parse_json(T.JSON.json(checks))
    claims=[Dict(k=>row[k] for k in string.(T.VERDICT_INPUTS)) for row in original]
    @test T.expand_effect_verdicts!(deepcopy(wire),claims,digest)["effect_query_checks"]==original
    @test_throws ErrorException T.expand_effect_verdicts!(deepcopy(wire),reverse(claims),digest)
    @test_throws ErrorException T.expand_effect_verdicts!(deepcopy(wire),claims,"another")
    for mutate in (t->(t["slots"][3]=2),t->(t["templates"][1]["status"]="refuted"),t->(t["slots"][1]=2),t->pop!(t["slots"]),t->(t["templates"][1]["event"]="changed"),
            t->(t["templates"][2]["query_ref"]="other"),t->(t["count"]=1),t->push!(t["templates"],last(t["templates"])))
        wrong=deepcopy(wire)
        mutate(wrong["effect_query_checks"])
        @test_throws ErrorException T.expand_effect_verdicts!(wrong,claims,digest)
    end
end

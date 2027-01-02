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

@testset "少数附带先前证据的判决不再阻止整批封存" begin
    T=TddESCat
    n=T.EFFECT_DECLARATIONS_CHUNK_ROWS+1
    sha=T.content_hash("decision-v2")
    view=(format="sealed-effect-coverage/v1",decision_sha256=sha,count=n)
    ordinary(i)=(definition="v",channel="read",context="scope",qualification="q",query_ref=T.content_hash(string(i)),
        definition_version="a",semantic_digest="b",actual=nothing,raw_value=nothing,raw_effect=nothing,
        observable=false,observation_reason=:unread,applicability=:applicable,agreement=:unknown,
        status=:unknown,independent=true,joint_status=:unresolved,phase=-1,window=:final,event="paid")
    checks=NamedTuple[ordinary(i) for i in 1:n]
    for i in (2,4,7)
        checks[i]=merge(checks[i],(prior_evidence=i==2 ? nothing : (status=:refuted,event="source"),))
    end
    table=T.pack_effect_verdicts(checks,view)
    @test table.format=="sealed-effect-verdicts/v2" && length(table.templates)==3
    wire=T.parse_json(T.JSON.json((;coverage=(queries=view,),event_ref="paid",effect_query_checks=table)))
    original=T.parse_json(T.JSON.json(checks))
    claims=[Dict(k=>row[k] for k in string.(T.VERDICT_INPUTS)) for row in original]
    decoded=T.expand_effect_verdicts!(deepcopy(wire),claims,sha)["effect_query_checks"]
    @test isequal(decoded,original)
    @test !haskey(decoded[1],"prior_evidence") && isnothing(decoded[2]["prior_evidence"])
    decoded[4]["prior_evidence"]["event"]="updated"
    @test decoded[7]["prior_evidence"]["event"]=="source"
    for mutate in (t->(t["format"]="sealed-effect-verdicts/v1"),
                   t->pop!(t["templates"][3],"prior_evidence"),
                   t->(t["templates"][3]["prior_evidence"]["event"]=1),
                   t->(t["templates"][3]["prior_evidence"]["status"]="supported"),
                   t->(t["templates"][2]["prior_evidence"]=Dict("status"=>"supported")),
                   t->(t["templates"][1]["extra"]=true))
        changed=deepcopy(wire)
        mutate(changed["effect_query_checks"])
        @test_throws ErrorException T.expand_effect_verdicts!(changed,claims,sha)
    end
    @test_throws ErrorException T.expand_effect_verdicts!(deepcopy(wire),reverse(claims),sha)
    obs=(interface="i",operand=(instance="a",value=1),value=nothing,model="m",port=1,
        query=checks[4].query_ref,status=:unknown)
    checks[4]=merge(checks[4],(typed_observation=obs,))
    table=T.pack_effect_verdicts(checks,view)
    wire=T.parse_json(T.JSON.json((;coverage=(queries=view,),event_ref="paid",effect_query_checks=table)))
    restored=T.expand_effect_verdicts!(deepcopy(wire),claims,sha)["effect_query_checks"]
    @test isequal(restored,T.parse_json(T.JSON.json(checks)))
    # Even a newly sealed assignment cannot move a typed observation to another query.
    bad=deepcopy(wire)
    target=bad["effect_query_checks"]
    target["templates"][target["slots"][4]]["typed_observation"]["query"]=checks[1].query_ref
    target["output_sha256"]=T.compute_digest(Dict(k=>target[k] for k in ("templates","slots")))
    @test_throws ErrorException T.expand_effect_verdicts!(bad,claims,sha)
    checks[1]=merge(checks[1],(prior_evidence=(status=:unknown,event=17),))
    @test T.pack_effect_verdicts(checks,view)===checks
end

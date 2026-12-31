using Test,TddESCat

@testset "数值守卫只共享不可变证明，按原读者独立修订并恢复" begin
    T=TddESCat
    function fixture()
        f=T.ScalarFrontier()
        for (event,value) in [("p",0),("n",1)]
            state=(features=Dict("f$i"=>value for i in 1:24),slots=Dict{String,Int}())
            T.observe_numeric!(f,event,0,value,state;guard_input=(instance="meter",meters=()))
        end
        return f
    end
    left,right=Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        fixture(),fixture()
    end
    key=(T.ScalarProgram(0),(("f1",0),))
    a,b=left.claims[key],right.claims[key]
    @test a.answers !== b.answers
    @test Base.tail(a.numeric_cover) isa T.FrozenNumericBody
    for suffix in ((;numeric_cover=Base.tail(a.numeric_cover)),
                   (;cover_only=false,numeric_cover=Base.tail(a.numeric_cover)))
        byref=T.CognitiveEpoch()
        T.pack_cognition(suffix;epoch=byref)
        repeated=T.pack_cognition(suffix;epoch=byref)
        @test repeated.incremental.proof_reuses==repeated.incremental.proof_references==1
        @test repeated.sealed==1 && repeated.examined==0
        complete=T.pack_cognition(suffix;epoch=byref,full_walk=true)
        @test complete.root==repeated.root && complete.examined>0 && complete.sealed==0
    end
    @test a.numeric_cover===b.numeric_cover
    @test_throws Exception setindex!(a.numeric_cover.negatives,"another",1)
    @test_throws Exception push!(a.numeric_cover.cover.requirements[1].columns,2)
    @test_throws ErrorException T.FrozenProofColumn{NamedTuple}([(;source="n",columns=[1])])
    epoch=T.CognitiveEpoch()
    save()=T.pack_cognition((;left,right);epoch)
    wire(p)=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,p.root)))
    first=save()
    @test first.incremental.proof_reuses>0
    @test first.incremental.new_slots==first.examined
    old=wire(first)
    @test any(x->x[1]=="proof_column",old["nodes"])
    clone=T.unpack_cognition(old)
    @test clone.left.claims==left.claims && clone.right.claims==right.claims
    @test clone.left.claims[key].numeric_cover===clone.right.claims[key].numeric_cover
    @test clone.left.claims[key].answers!==clone.right.claims[key].answers
    changed=save()
    @test changed.incremental.proof_references==changed.incremental.proof_reuses>0
    @test changed.incremental.unchanged_slots==changed.examined
    left.claims[key].answers["p"]=:counterexample
    revision=save()
    @test revision.incremental.changed_slots>0
    state=T.unpack_cognition(wire(revision))
    @test state.left.claims[key].answers["p"]==:counterexample
    @test state.right.claims[key].answers["p"]==:positive
    @test T.unpack_cognition(old).left.claims[key].answers["p"]==:positive
    bad=deepcopy(old)
    target=findfirst(x->x[1]=="proof_column",bad["nodes"])
    bad["nodes"][target][3]=Any[Any["ref",target]]
    @test_throws ErrorException T.unpack_cognition(bad)
end

@testset "关系见证只保留完整依赖，失败、未定和替代证明可继续查验" begin
    T=TddESCat
    record(kind,parents,events)=Dict{String,Any}("kind"=>kind,"parents"=>parents,"event_reads"=>events)
    dag=Dict("left"=>record("atom",String[],["a"]),"right"=>record("atom",String[],["b"]),
        "failed"=>record("and",["left"],["counter"]),"unread"=>record("atom",String[],["unknown"]),
        "unused"=>record("atom",String[],["noise"]),"answer"=>record("or",["left","right"],String[]))
    function packet()
        generation=Dict("proposals"=>[Dict("counterexample"=>Dict("index"=>1,"witness"=>"failed"),
            "unknown"=>Dict("index"=>1,"witness"=>"unread"))])
        Dict{String,Any}("comparison"=>[Dict{String,Any}("witnesses"=>["answer"],"dag"=>dag)],
            "guard_generation"=>generation)
    end
    cert=T.guard_witness_closure!(packet())
    selected=only(cert["comparison"])["dag"]
    @test length(dag)==6 && length(selected)==5 && !haskey(selected,"unused")
    @test cert["witness_closure"]==Dict("version"=>1,"offered"=>6,"retained"=>5)
    function check(d,withdrawn)
        T.relation_support((;witnesses=d,withdrawn=Set(withdrawn)),"answer")
    end
    for withdrawn in (String[],["a"],["b"],["a","b"],["answer"])
        @test check(dag,withdrawn)==check(selected,withdrawn)
    end
    @test check(selected,["a"]).valid
    @test !check(selected,["a","b"]).valid
    delete!(dag,"left")
    @test_throws ErrorException T.guard_witness_closure!(packet())
end

@testset "票据引用绑定原派发、原次序和内容版本，可变别名与撤回仍被重访" begin
    T=TddESCat
    alias=[1,2]
    rows(i)=T.FrozenReceiptClaims(NamedTuple[(;query_ref="q$i")])
    forecasts=[(;choice=(;model=(;id=i,values=[[j] for j in 1:60]),fragment=alias),claims=rows(i)) for i in 1:2]
    ticket=(;kind=:action,decision_sha256="decision",item=(;forecasts))
    state=(;alias)
    dispatch=(;run=(;state,ticket,intervention=nothing))
    work=(;event="confirmed",ticket)
    owners=(;run=(;state,ticket=nothing,intervention=work))
    progress=(;open=Dict("confirmed"=>Dict("decision"=>"decision","dispatch"=>"origin")))
    epoch=T.CognitiveEpoch()
    epoch.parent="origin"
    packed=T.pack_cognition(dispatch;epoch)
    previous=Dict("changes"=>Dict("phase"=>"dispatch"),"graph"=>Dict("root"=>packed.root))
    candidate()=T.prior_dispatch_forecasts(epoch,previous,work,progress)
    @test candidate()===forecasts
    reverse!(forecasts)
    @test isnothing(candidate())
    reverse!(forecasts)
    epoch.parent="other"
    @test isnothing(candidate())
    epoch.parent="origin"
    push!(alias,3)
    sealed=T.pack_cognition(owners;epoch,dispatch_forecasts=candidate())
    @test sealed.incremental.dispatch_forecasts==2
    @test sealed.examined+100<sealed.reachable
    wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,sealed.root)))
    restored=T.CognitiveEpoch()
    live=T.unpack_cognition(wire;epoch=restored)
    @test live.run.state.alias === live.run.intervention.ticket.item.forecasts[1].choice.fragment
    @test live.run.state.alias==[1,2,3]
    @test restored.live==BitSet(values(restored.objects))
    @test all(restored.by_slot[slot]===v for (v,slot) in restored.objects)
    settled=T.pack_cognition((;state=live.run.state);epoch=restored)
    @test length(restored.live)==settled.reachable
    @test length(restored.free)>100
    @test all(isnothing(restored.by_slot[i]) for i in restored.free)
    @test isempty(intersect(restored.live,BitSet(restored.free)))
end

@testset "新增叶向量只对前一根的同类型有序内容计重复" begin
    T=TddESCat
    e=T.CognitiveEpoch()
    left=[1,2]
    original=T.pack_cognition((;left,unused=[1,2]);epoch=e)
    @test original.incremental.new_leaf_slots==2
    @test original.incremental.new_leaf_prior_matches==0
    reverse!(left)
    after=T.pack_cognition((;left,copy=[1,2],reversed=[2,1],text=["1","2"]);epoch=e)
    @test after.incremental.new_leaf_slots==3
    @test after.incremental.new_leaf_prior_matches==1
    @test after.incremental.changed_slots==1
    @test sum(values(e.leaf_values))==4
    wire=T.parse_json(T.JSON.json((;schema_version=1,e.types,nodes=e.nodes,after.root)))
    resumed=T.CognitiveEpoch()
    T.unpack_cognition(wire;epoch=resumed)
    @test resumed.leaf_values==e.leaf_values
    final=T.pack_cognition((;latest=["1","2"]);epoch=resumed)
    @test final.incremental.new_leaf_slots==final.incremental.new_leaf_prior_matches==1
    @test sum(values(resumed.leaf_values))==1
    T.pack_cognition((;done=true);epoch=resumed)
    @test isempty(resumed.leaf_values)
end

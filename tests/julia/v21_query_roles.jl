using Test, TddESCat

@testset "数值状态对齐同一批次的独立读数，修订与扩展字段保留原文" begin
    T=TddESCat
    library=T.query_role_library()
    a=(slots=Dict("a"=>1,"b"=>2),features=Dict("frame"=>4,"action"=>2))
    b=(slots=Dict("b"=>2,"a"=>1),features=Dict("action"=>2,"frame"=>4))
    first_key=T.query_state_id!(library,a)
    @test first_key==T.query_state_id!(library,b)==T.response_digest(a)
    @test length(library.observations)==length(library.states)==1
    a.features["action"]=3
    second_key=T.query_state_id!(library,a)
    @test first_key!=second_key==T.response_digest(a)
    a.slots["b"]=5
    third_key=T.query_state_id!(library,a)
    @test third_key==T.response_digest(a) && third_key ∉ (first_key,second_key)
    @test T.query_state_id!(library,b)==first_key
    @test library.states[first_key]==T.parse_json(T.JSON.json(b))
    legacy=(;b.features,b.slots)
    @test T.query_state_id!(library,legacy)==first_key
    extended=(;b...,extra=true)
    @test T.query_state_id!(library,extended)==T.response_digest(extended)!=first_key
    @test length(library.observations)==3 && length(library.states)==4
    @test length(library.state_ids)==2
    @test !hasproperty(T.frozen_query_roles(library),:observations)
    @test isempty(T.query_role_library().observations)
end

@testset "受阻数值语言在同次提议内共享，异源和撤回隔离" begin
    T=TddESCat
    frame=zeros(UInt8,4,5)
    frame[2,2]=3
    groups=T.public_components(frame)
    model=T.EffectModel(:count,T.shape_template(first(groups)),nothing,[0],T.ColorCell[],false)
    mk(id)=T.result_model(model,frame,groups,(),Dict("id"=>id);history=[3])
    part=mk(1)
    raw=T.numeric_read_contract(model,part)
    legacy=T.effect_dimension_evidence(1,model,part)
    @test legacy.contract==T.query_scope!(nothing,raw)
    library=T.query_role_library()
    actual=T.effect_dimension_evidence(1,model,part;library)
    @test haskey(library.states,actual.contract["state"])
    @test isempty(library.languages[actual.contract["language"]])
    scope=copy(actual.contract)
    scope["language"]=Dict()
    scope["state"]=library.states[scope["state"]]
    @test merge(actual,(contract=scope,))==legacy
    other=T.effect_dimension_evidence(1,model,mk(3);library)
    @test other.contract["state"]!=actual.contract["state"]
    @test length(library.states)==2 && length(library.languages)==1

    common=(;parent="R",reads=["r1","r2"],occurrences=[(;observed_at="r1")])
    varying=(;parent="S",reads=["s1"],occurrences=[])
    roles=Dict("shared"=>common,"local"=>varying)
    a=merge(raw,(;language=roles))
    b=merge(raw,(;language=Dict("shared"=>common)))
    c=merge(raw,(;language=Dict("shared"=>merge(common,(reads=["r2","r3"],)))))
    ids=[T.query_scope!(library,x)["language"] for x in (a,b,c,a,deepcopy(a))]
    @test length(unique(ids))==3 && ids[1]==ids[4]==ids[5]
    @test length(library.roles)==3 && length(library.role_ids)==5
    @test length(library.languages)==4 && length(library.states)==2
    frozen=T.frozen_query_roles(library)
    @test Set(keys(frozen))==Set((:version,:roles,:languages,:states))
    @test frozen.version===1
    @test all(T.compute_digest(v)==k for d in (frozen.roles,frozen.languages,frozen.states) for (k,v) in d)
    @test frozen.languages[ids[1]]["shared"]==frozen.languages[ids[2]]["shared"]
    @test frozen.languages[ids[1]]["shared"]!=frozen.languages[ids[3]]["shared"]
    old=T.response_digest(frozen)
    push!(common.reads,"new")
    next=T.query_role_library()
    @test T.query_scope!(next,a)["language"]!=first(ids)
    @test T.response_digest(frozen)==old
    obs=(;levels_completed=0)
    choice=(;action=Dict("id"=>1),question="a")
    arbitration=(;candidates=[],without_query=choice,choice)
    legacy_batch=T.query_batch("prev",obs,"context",false)
    active=T.query_batch("prev",obs,"context",false;share_roles=true)
    @test !hasproperty(T.freeze_query_batch(legacy_batch,arbitration),:role_library)
    @test isempty(T.freeze_query_batch(active,arbitration).role_library.roles)
end

@testset "受阻提案的直接编码与原始协议一致，读数改动后重新计量" begin
    T=TddESCat
    action=Dict("id"=>6,"x"=>14,"y"=>13)
    context="same"
    request=(;use="local_effect",action,window="final")
    reader=(;kind=:quantity_samples,cells=[(1,2,UInt8(3))],evidence=Dict("values"=>Any[true,0,nothing]))
    probe=(;action,probe=reader)
    @test T.projection_wire_safe(probe)
    @test T.projection_digest(probe)==T.response_digest(probe)
    seen=String[]
    for value in Any[true, false, "0", 0, Symbol("有色"), 0.125]
        reader.evidence["values"][1]=value
        bindings=[(;action,readers=["query"],rejections=[probe])]
        batch=T.query_batch("before",(;levels_completed=0),context,false;share_roles=true)
        reason="competing_measurement_successors"
        ticket=T.register_blocked_query!(T.RelationAgenda(),batch,request,(;owner="relation"),bindings,reason)
        @test ticket.version==T.response_digest((;context,bindings,reason))
        @test T.projection_wire_safe(bindings)==!(value isa AbstractFloat)
        expected=T.semantic_hash((;context,action,producers=["instance"],reason,probes=[T.response_digest(reader)]))
        binding=(;action,producers=["instance"],reason,readers=["query"])
        @test T.query_trial_key(context,binding,Dict("query"=>probe))==expected
        push!(seen,ticket.version)
    end
    @test allunique(seen)
end

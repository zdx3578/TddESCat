using Test, TddESCat

const T = TddESCat

struct CountedScalarSlots
    bindings::Dict{String,Int}
    reads::Ref{Int}
end

function Base.get(slots::CountedScalarSlots,key,default)
    slots.reads[]+=1
    return get(slots.bindings,key,default)
end

@testset "One scalar execution supplies every applicable guard" begin
    frontier=T.ScalarFrontier()
    push!(frontier.order,"training")
    frontier.rows["training"]=(;reads=["training"])
    program=T.ScalarProgram(0,("source",))
    for guard in ((),(("visible",1),),(("unread",1),),(("visible",0),))
        frontier.claims[(program,guard)]=(;answers=Dict("training"=>:positive))
    end
    slots=CountedScalarSlots(Dict("source"=>3),Ref(0))
    state=(;slots,features=Dict("visible"=>1))
    images=T.numeric_images(frontier,state,2;upper=4)
    @test slots.reads[] == 1
    @test [row.expression.guard for row in images] == [(),(("unread",1),),(("visible",1),)]
    @test [row.applicable for row in images] == [T.proven,T.unknown_truth,T.proven]
    @test all(row->row.value==3 && row.reads==["training"],images)
    for features in (Dict("visible"=>1,"unread"=>1),Dict("visible"=>1),Dict("visible"=>0,"unread"=>0))
        binding=(;slots,features)
        for upper in (2,3)
            @test T.numeric_consensus(T.numeric_successors(frontier,binding,2;upper)) ==
                T.numeric_consensus(T.numeric_images(frontier,binding,2;upper))
        end
    end

    slots.bindings["source"]=5
    previous_reads=slots.reads[]
    rebound=T.numeric_images(frontier,state,2;upper=4)
    @test slots.reads[] == previous_reads+1
    @test length(rebound) == length(images)
    @test all(row->isnothing(row.value),rebound)
end

@testset "The ordinary numeric binding cache reuses exact states and rebinds changed ones" begin
    frame=zeros(UInt8,8,8)
    frame[3,3]=3
    groups=T.public_components(frame)
    template=T.shape_template(only(s for s in groups if first(s)[3]==3))
    effect=T.EffectModel(:count,template,nothing,[1,1],T.ColorCell[],false)
    T.observe_numeric!(effect.numeric,"training",1,1,T.numeric_state(1))
    cache=IdDict{T.ScalarFrontier,Dict{Any,NamedTuple}}()
    action=Dict("id"=>1)
    other=Dict("id"=>2)
    plain=T.result_model(effect,frame,groups,[],action)
    initial=T.result_model(effect,frame,groups,[],action;numeric_cache=cache)
    same=T.result_model(effect,copy(frame),groups,[],action;numeric_cache=cache)
    changed=T.result_model(effect,frame,groups,[],other;numeric_cache=cache)
    @test initial == same == plain
    @test same.images === initial.images
    @test changed.numeric_obligations === initial.numeric_obligations
    @test changed.images !== initial.images
    @test changed == T.result_model(effect,frame,groups,[],other)

    rule=T.JointMechanism("trial-count",1,[effect],String[],"training",
        T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    trial=T.PublicTrial(T.MotionExample("event","before",1,frame,frame,[0]),action)
    full=T.evaluate_joint_rule(rule,frame,groups,T.enclosure_pairs(groups),action;history=[0])
    training=T.evaluate_joint_rule(rule,frame,groups,T.enclosure_pairs(groups),action;
        history=[0],trial_consensus_only=true)
    @test full.truth==training.truth==T.proven
    @test !isempty(only(full.fragments).images) && !hasproperty(only(training.fragments),:images)
    @test only(full.fragments).expected==only(training.fragments).expected
    measured=T.measure_joint((model=rule,fragments=full.fragments),frame)
    actual=T.evaluate_joint_trial(rule,trial)
    @test actual.verdict==T.joint_query_truth(measured.assessments)==T.proven
    @test T.effect_role_query(:count,only(actual.roles))==
        T.effect_role_query(:count,T.effect_role(only(full.fragments)))
end

@testset "Reused definitions leave full fresh queries and withdrawals at the original scope" begin
    frame=zeros(UInt8,8,8)
    action=Dict("id"=>1)
    support=T.ColorCell[(2,2,0x03)]
    effect=T.EffectModel(:count,support,nothing,[1,2],T.ColorCell[],false)
    rule=T.JointMechanism("count-rule",1,[effect],["definition"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    guard=T.RecentAction(2)
    condition=T.GuardSearch(T.MotionPredicate[guard],["training"],String[],String[],true,true,1)
    active=T.ActiveMechanism(rule,condition,String[],String[])
    expression=(;code="0",ports=("source",),guard=(("visible",1),))
    mutable_expression=Dict("kind"=>"fixture","parameters"=>[1,2])

    function declarations(source;expr=expression, history=[2], count=1, value=2, context="scene",
                          feedback=Dict(), retired=NamedTuple[])
        image=(;expression=expr,value,applicable=T.proven,reads=[source*"-input"])
        part=(;family=:count,basis=count,instance="visible",token_support=support,expected=value,images=[image])
        selected=(;fragments=[part],reason="published_joint_effects")
        return T.frozen_effect_queries(active,selected,frame,history,context,feedback;
            source,action,retired,transients=nothing,version="version",digest="meaning")
    end

    expected=declarations("before-a")
    expected_false=declarations("before-b";history=[3],value=4,context="scene-b")
    expected_rebound=declarations("before-b";count=2)
    @test length(expected) == 2
    @test [q.semantics for q in expected] == [:sufficient,:total]
    for query in expected
        reference=T.JSON.json([rule.id,query.channel,[T.predicate_record(guard)],expression,string(query.semantics)])
        @test query.definition == T.content_hash(reference)
    end
    memo=T.EffectDefinitionMemo()
    Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>memo) do
        @test declarations("before-a") == expected
        @test length(memo.current.encodings) == 1
        @test length(only(values(memo.current.hashes))) == 1
        encoding=only(values(memo.current.encodings))
        cached=only(values(only(values(memo.current.hashes))))
        T.next_effect_definition_prefix!()
        @test declarations("before-b";history=[3],value=4,context="scene-b") == expected_false
        @test declarations("before-b";count=2) == expected_rebound
        @test only(values(memo.current.encodings)) === encoding
        @test only(values(only(values(memo.current.hashes)))) === cached
        @test [q.definition for q in expected_rebound] == [q.definition for q in expected]
        @test [q.query_ref for q in expected_rebound] != [q.query_ref for q in expected]
        @test [q.qualification for q in expected_rebound] != [q.qualification for q in expected]
        @test all(q->"before-a-input" ∉ q.reads && "before-b-input" in q.reads,expected_rebound)

        refused=first(expected)
        feedback=Dict((refused.definition,refused.qualification)=>(;status=:refuted,event="counterexample"))
        retired=NamedTuple[]
        surviving=declarations("before-b";feedback,retired)
        @test only(retired).cause == "counterexample"
        @test only(retired).query.definition == refused.definition
        @test only(surviving).semantics == :total

        mutable_before=declarations("before-b";expr=mutable_expression)
        mutable_expression["parameters"][1]=9
        mutable_after=declarations("before-b";expr=mutable_expression)
        @test [q.definition for q in mutable_before] != [q.definition for q in mutable_after]
        other=@async (T.effect_definition_memo(),declarations("before-a"))
        @test fetch(other) == (nothing,expected)
    end

    bounded=T.EffectDefinitionMemo(budget=1)
    Base.ScopedValues.with(T.EFFECT_DEFINITION_MEMO=>bounded) do
        @test declarations("before-a") == expected
        @test isempty(bounded.current.encodings) && isempty(bounded.current.hashes)
    end
end

using Test, TddESCat

@testset "发前覆盖与隔离历史分别冻结并在恢复后重建" begin
    T=TddESCat
    scene=zeros(UInt8,4,4)
    obs(ref,prior,id)=(event=Dict("event_id"=>ref,"before_ref"=>prior),
        observation=T.PublicObservation("game","a",[scene],"NOT_FINISHED",0,1,
            Dict("id"=>id),[1,7],false))
    agenda=T.RelationAgenda()
    search=T.PublicFrontier()
    before=obs("reset",nothing,0)
    for (n,id) in enumerate([7,1,7,1,7,7])
        frozen=T.frozen_context_coverage(search,agenda,before.observation)
        parent=agenda.previous
        after=obs("e$n",before.event["event_id"],id)
        relation=T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
        @test relation.coverage_prior==(parent==0 ? nothing : "e$(parent)")
        @test isnothing(relation.prior)
        @test agenda.samples[n].coverage_previous==parent && agenda.samples[n].preceding==0
        @test agenda.previous==(id==7 ? 0 : n)
        @test isnothing(T.frontier_observe!(search,agenda))
        gain=T.frontier_binding_gain(search,agenda,frozen)
        @test isnothing(gain)==(n>=4)
        @test_throws ErrorException T.frontier_binding_gain(search,agenda,merge(frozen,(;level=99)))
        agenda,search=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((agenda,search)))))
        @test T.frontier_binding_gain(search,agenda,frozen)==gain
        before=after
    end
    empty=(T.relation_context(before.observation),())
    previous=(first(empty),((1,-1,-1),))
    @test search.outcomes[empty][(7,-1,-1)]==[1,6]
    @test search.outcomes[previous][(7,-1,-1)]==[3,5]
    @test isnothing(T.frontier_successor(agenda,[3,5]))
    @test length(T.frontier_response_matrix(search,agenda,first(empty)).rows)==2
    earlier=obs("e7","e6",1)
    T.observe_relations!(agenda,before,earlier,T.observed_effects(before,earlier),nothing,NamedTuple[],nothing)
    failed=(event=Dict("event_id"=>"e8","before_ref"=>"e7"),
        observation=T.PublicObservation("game","a",[scene],"GAME_OVER",0,1,Dict("id"=>7),[1,7],false))
    r=T.observe_relations!(agenda,earlier,failed,T.observed_effects(earlier,failed),nothing,NamedTuple[],nothing)
    @test isnothing(r.prior) && r.coverage_prior=="e7"
    @test T.observed_failure_index(agenda,first(empty),(7,-1,-1),7)==8
    @test !T.observed_failure(agenda,first(empty),(7,-1,-1),0)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda))))
    @test T.observed_failure(restored,first(empty),(7,-1,-1),7)
    @test !T.observed_failure(restored,first(empty),(7,-1,-1),0)
end

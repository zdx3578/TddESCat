using Test,TddESCat

@testset "派发清单保持完整命令、提前排除和无票旁读" begin
    T=TddESCat
    click=Dict("id"=>6,"x"=>17,"y"=>3)
    other=merge(click,Dict("x"=>18))
    circuit(v)=(;action=other,intent=:experiment,information=v,obligation=(;circuit="test"))
    item=(action=click,reason="uncovered")
    policy=(action=other,obligation="no_proof")
    experiment=(round=0,cursor=1,action=click,independent=true)
    program=(;item=(;action=other,reason="execute",program_interface=(ready=true,qualified=false)),
        note=Dict("use_scope"=>"test"),forecast=nothing)
    function choose(service=T.ServiceRound())
        T.task_arbitration(item,nothing,nothing,nothing,experiment;program=false,continuing_contact=false,
            conditional=false,object_probes=false,service,qualify=_->false,policy,
            circuit=[circuit(-1.0),circuit(0.0)],program_offers=[program],compatible_service_votes=true)
    end
    arb=choose()
    @test arb.choice.action==click && length(arb.served)==2
    @test length(arb.precluded)==3
    @test [p.reason for p in arb.precluded]==[:invalid_information,:interface_unavailable,:policy_unqualified]
    inventory=T.dispatch_inventory(arb,"paid",click)
    @test count(==(:selected),inventory.decisions)==1
    @test count(==(:shared_vote),inventory.decisions)==1
    @test count(==(:no_information),inventory.decisions)==1
    @test inventory.root!=T.dispatch_inventory(arb,"another",click).root
    @test_throws ErrorException T.dispatch_inventory(arb,"paid",other)
    @test_throws ErrorException T.dispatch_inventory(merge(arb,(served=["foreign"],)),"paid",click)
    clock=T.ServiceRound()
    push!(clock.remaining,arb.choice.question)
    deferred=choose(clock)
    @test :deferred_round in T.dispatch_inventory(deferred,"paid",click).decisions
    phase=(question="read",action=click)
    shared=merge(arb,(;phase_companion=phase,served=sort!([arb.served;"read"]),ready=sort!([arb.ready;"read"])))
    @test T.dispatch_inventory(shared,"paid",click).companion=="read"
    @test_throws ErrorException T.dispatch_inventory(merge(shared,(ranking_ready=shared.ready,)),"paid",click)
    for (p,reason) in (((control_refutation=true,),:refuted_control),((preflight_gap=true,),:missing_required_queries),
            ((control_request=true,),:control_proof),((repair_request=true,),:missing_repair),
            ((unit=:unscored,),:unscored_literal),((survey_gate=(failed="previous",),),:failed_survey))
        @test T.unavailable_offer(merge(arb.choice,p),Dict())==reason
    end
    examples=Dict{String,Any}[]
    for isolated in (true,false)
        a=isolated ? arb : shared
        record=Dict{String,Any}("action"=>click,"before_ref"=>"paid","command_id"=>"c000000003",
            "task_arbitration"=>(;a.choice,a.candidates,a.ranking_ready,a.endpoint_blocked,a.ready,a.served,
                phase_companion=get(a,:phase_companion,nothing)),
            "question_contracts"=>[(;question=q,action=click,before_ref="paid") for q in a.served])
        session=Dict("dispatch_inventory_version"=>1,"dispatch_registration_version"=>1)
        T.register_dispatch!(record,session,false;unfinished=isolated ? Dict("open"=>true) : nothing)
        T.seal_dispatch_inventory!(record,a)
        saved=T.receipt_dispatch_inputs(record,"seal","paid",nothing,a.choice).decision_record
        wire=T.parse_json(T.JSON.json(record))
        T.check_inventory_ticket(wire,saved)
        push!(examples,deepcopy(wire))
        @test wire["dispatch_inventory"]["mode"]==(isolated ? "isolated" : "ordinary")
        wire["dispatch_inventory"]["primary"]=0
        @test_throws ErrorException T.check_inventory_ticket(wire,saved)
        @test_throws ErrorException T.check_inventory_ticket(wire,merge(saved,Dict("dispatch_inventory_version"=>0)))
    end
    haskey(ENV,"TDDE_DISPATCH_INVENTORY") && T.atomic_json(ENV["TDDE_DISPATCH_INVENTORY"],examples)
end

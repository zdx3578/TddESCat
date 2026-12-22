using Test, TddESCat

const TC = TddESCat

function contrast_receipt(ref,previous,frame,action;available=[1,2,6])
    observation = TC.PublicObservation("minimal-contrast","public-test",[copy(frame)],
        "NOT_FINISHED",0,1,action,available,false)
    return (;event=Dict("event_id"=>ref,"before_ref"=>previous),observation)
end

@testset "A three-action confirmation remains one independent trial" begin
    agenda = TC.RelationAgenda()
    base = zeros(UInt8,20,20)
    base[3:4,3:4] .= 2
    before = contrast_receipt("reset",nothing,base,Dict("id"=>0))
    action = Dict("id"=>1)
    for index in 1:4
        frame = copy(base)
        frame[3:4,3:4] .= UInt8(index+2)
        after = contrast_receipt("step-$index",before.event["event_id"],frame,action)
        group = index <= 3 ? "step-1" : "step-4"
        observed = TC.observe_relations!(agenda,before,after,TC.observed_effects(before,after),
            nothing,NamedTuple[],nothing;confirmation_group=group)
        @test observed.confirmation_group == (index <= 3 ? "step-1" : "step-4")
        before = after
    end
    single = (;support=[2,3],refuted=Int[])
    key = TC.action_key(action)
    @test TC.verified_instance(agenda,single,"new-context",key,3,0) == :unverified
    @test TC.verified_instance(agenda,single,agenda.samples[2].context,key,1,0) == :bound
    independent = (;support=[2,3,4],refuted=Int[])
    @test TC.verified_instance(agenda,independent,"new-context",key,4,0) == :replicated
    # A missing confirmation receipt cannot establish independence.
    agenda.confirmation_groups[4] = nothing
    @test TC.verified_instance(agenda,independent,"new-context",key,4,0) == :unverified
    agenda.confirmation_groups[4] = "step-4"
    contradicted = (;support=[2,3,4],refuted=[3])
    @test TC.verified_instance(agenda,contradicted,"new-context",key,4,0) == :unverified
    @test length(agenda.samples) == 4
    @test TC.relation_history_key(agenda,"new-context",3;scope=TC.RelationHistoryScope(3,false)) ==
        (key,key,key)
    # A damaged receipt-to-group index must fail closed, rather than promote
    # the missing group to a fresh independent observation.
    recorded_group = pop!(agenda.confirmation_groups,3)
    @test_throws KeyError TC.verified_instance(agenda,single,"new-context",key,3,0)
    agenda.confirmation_groups[3] = recorded_group
end

@testset "Cross-object transfer also needs distinct confirmation origins" begin
    for one_group in (true,false)
        agenda = TC.RelationAgenda()
        frame = zeros(UInt8,20,20)
        frame[3:4,3:4] .= 2
        frame[12:13,12:13] .= 2
        before = contrast_receipt("reset",nothing,frame,Dict("id"=>0))
        for (index,(x,y)) in enumerate(((2,2),(11,11)))
            action = TC.click_action((x,y))
            frame = copy(frame)
            frame[y+1:y+2,x+1:x+2] .= 3
            after = contrast_receipt("click-$index",before.event["event_id"],frame,action)
            group = one_group ? "click-1" : "click-$index"
            TC.observe_relations!(agenda,before,after,TC.observed_effects(before,after),
                nothing,NamedTuple[],nothing;confirmation_group=group)
            before = after
        end
        producer = (;support=[1,2],refuted=Int[])
        scope = TC.verified_instance(agenda,producer,"new-context",(6,15,15),2,0)
        @test scope == (one_group ? :unverified : :replicated)
    end
end

function contrast_obligation(consumer;isolated=true,pixels=0,candidates=1,available_changes=Int[])
    slots = [(;writer=1,output_port=port,producer="observed",relation="role-$port")
        for port in 1:candidates]
    spans = pixels == 0 ? NTuple{5,Int}[] : [(0,0,pixels-1,0,1)]
    uncontrolled = (;pixel_spans=spans,available_added=available_changes,available_removed=Int[],
        observed_before="before",prepared_before="prepared")
    return (;writer=1,output_port=1,producer="observed",relation="role-1",consumer,
        comparison_context="current",candidates=slots,uncontrolled,isolated)
end

@testset "Reachable single-factor contrasts precede older mixed comparisons" begin
    agenda = TC.RelationAgenda()
    frame = zeros(UInt8,20,20)
    frame[3:4,3:4] .= 2
    before = contrast_receipt("start",nothing,frame,Dict("id"=>0))
    for id in (1,2)
        changed = copy(frame)
        changed[3:4,3:4] .= UInt8(id+2)
        after = contrast_receipt("source-$id",before.event["event_id"],changed,Dict("id"=>id))
        TC.observe_relations!(agenda,before,after,TC.observed_effects(before,after),nothing,NamedTuple[],nothing)
        before = after
    end
    observation = before.observation
    context = TC.relation_context(observation)
    mixed = contrast_obligation(1;isolated=false,pixels=6,candidates=2)
    isolated = contrast_obligation(2)
    agenda.uses.omissions[context] = Dict((1,-1,-1)=>mixed,(2,-1,-1)=>isolated)
    decision = (;groups=TC.public_components(last(observation.frames)))
    trial = TC.omitted_preparation_experiment(agenda,observation,decision,context)
    @test trial.action == Dict("id"=>2)
    @test trial.obligation.isolated
    @test TC.frontier_omission_at(agenda,context,agenda.previous,[1,2]).experiment == (2,-1,-1)
    @test TC.frontier_omission_at(agenda,context,agenda.previous,[1]).experiment == (1,-1,-1)
    @test isnothing(TC.frontier_omission_at(agenda,context,agenda.previous,Int[]))
    @test TC.omission_priority(contrast_obligation(2;isolated=false,pixels=1)) <
        TC.omission_priority(mixed)
    @test !mixed.isolated
    @test TC.omission_priority(contrast_obligation(2;isolated=false,pixels=0,candidates=1)) <
        TC.omission_priority(contrast_obligation(1;isolated=false,pixels=0,candidates=2))
    failed = (context,TC.previous_key(agenda,agenda.previous),(2,-1,-1))
    agenda.failures[failed] = 2
    @test TC.omitted_preparation_experiment(agenda,observation,decision,context).action == Dict("id"=>1)
end

@testset "Required confirmation keeps one arbitration owner" begin
    base = (;action=Dict("id"=>2),reason="ordinary")
    recovery = (;action=Dict("id"=>3),intent=:recover_confirmed_progress)
    confirmation = (;action=Dict("id"=>6,"x"=>17,"y"=>29),origin="source-confirmation")
    service=TC.ServiceRound()
    push!(service.remaining,TC.service_question_key(:repeat_confirmation,(confirmation.origin,nothing,nothing)))
    selected = TC.task_arbitration(base,nothing,nothing,recovery,nothing;
        program=true,continuing_contact=false,conditional=false,object_probes=true,confirmation,service)
    @test selected.choice.source == :repeat_confirmation
    @test selected.choice.action == confirmation.action
    @test selected.baseline.source == :program && selected.baseline.action==base.action
    @test any(p->p.source==:relation && p.action==recovery.action,selected.candidates)
    @test count(row->row.source == :repeat_confirmation,selected.candidates) == 1
end

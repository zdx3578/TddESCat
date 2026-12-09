using TddESCat
using Test

const TC = TddESCat

function response_entry(step,action,frames)
    raw = TC.PublicObservation("phase-response-property","constructed-phase-response",frames,"NOT_FINISHED",
        0,1,action,[1,2,6],false)
    event = Dict("event_id"=>"phase-$step","before_ref"=>step==0 ? nothing : "phase-$(step-1)",
        "sequence"=>step+1,"response_blob"=>"response-$step","action"=>action,"completion"=>"confirmed")
    return (;event,observation=raw)
end

function observe_response!(agenda,before,after)
    effect = TC.observed_effects(before,after)
    return TC.observe_relations!(agenda,before,after,effect,nothing,NamedTuple[],nothing)
end

@testset "A reversible phase query reads exact support and supplies an ordinary contrast" begin
    frame = fill(0x00,8,8)
    raised = copy(frame)
    raised[3:4,3:4] .= 0x06
    displaced = copy(frame)
    displaced[6:7,6:7] .= 0x06
    response = [frame,raised,frame,raised,frame]
    other_response = [frame,displaced,frame,displaced,frame]
    reset = response_entry(0,Dict("id"=>0),[frame])
    a = response_entry(1,Dict("id"=>1),response)
    b = response_entry(2,Dict("id"=>1),response)
    alternate = response_entry(3,Dict("id"=>2),response)
    moved = response_entry(3,Dict("id"=>2),other_response)
    short = response_entry(3,Dict("id"=>2),[frame,frame])
    agenda = TC.RelationAgenda()
    observed = observe_response!(agenda,reset,a)
    observe_response!(agenda,a,b)
    @test observed.phase_response.causal_status == :unresolved
    @test observed.phase_response.point_count == 4
    @test getproperty.(observed.phase_response.phases,:changed) == [0,4,0,4,0]
    @test TC.phase_response_summary(TC.receipt_pattern(b,moved)).scope != observed.phase_response.scope

    base = (action=b.observation.action,reason="uncovered")
    choice = (action=alternate.observation.action,reason="uncovered")
    decision = (ranked=[base,choice],groups=TC.public_components(frame))
    context = TC.relation_context(b.observation)
    offers = filter(o->o.intent==:test_phase_response,
        TC.relation_experiments(agenda,b.observation,decision,nothing,context))
    offer = only(offers)
    @test offer.action == alternate.observation.action
    @test offer.separation == 1
    @test Set(offer.reads) == Set(["phase-0","phase-1","phase-2"])
    @test getproperty.(offer.obligation.alternatives,:kind) == [:current_command,:scene_invariant,:preceding_command]
    @test isempty(TC.phase_response_experiments(agenda,b.observation,(ranked=[base],),context))
    service = TC.ServiceRound()
    vote() = TC.task_arbitration(base,nothing,nothing,offers,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,service)
    question = only(p.question for p in vote().candidates if p.reason=="test_phase_response")
    push!(service.remaining,question)
    arbitration = vote()
    @test arbitration.choice.action == choice.action
    task = TC.relation_task_record(arbitration.relation_offer)
    contracts = TC.freeze_question_contracts(arbitration,choice,b.event["event_id"],(),task)
    contract = only(c for c in contracts if c.question==question)
    @test contract.public_query.kind == :phase_response_contrast
    @test contract.public_query.before_ref == b.event["event_id"]

    function settle(actual)
        pattern = TC.receipt_pattern(b,actual)
        phase_responses = TC.phase_response_readings(contracts,b.observation,actual.observation,actual.event,pattern)
        receipt = (;event=actual.event["event_id"],phase_responses)
        return TC.public_relation_answer(contract.public_query,receipt,actual.event["event_id"])
    end
    confirmed = settle(alternate)
    @test confirmed.status == :resolved && confirmed.reason == :phase_predictions_distinguished
    @test getproperty.(confirmed.observed.verdicts,:result) == [:refuted,:supported,:supported]
    @test confirmed.observed.response_blob == "response-3"
    @test getproperty.(settle(moved).observed.verdicts,:result) == [:supported,:refuted,:refuted]
    @test settle(short).status == :pending
    @test count(isnothing,settle(short).observed.values) == 3
    @test_throws ErrorException TC.phase_response_readings(contracts,b.observation,moved.observation,moved.event,
        TC.receipt_pattern(a,b))

    phase_responses = TC.phase_response_readings(contracts,b.observation,alternate.observation,alternate.event,
        TC.receipt_pattern(b,alternate))
    settlement = TC.settle_service!(service,merge(arbitration,(;contracts)),alternate.event;
        observations=(;public=(;event=alternate.event["event_id"],phase_responses)))
    result = only(r for r in settlement.questions if r.question==question)
    @test result.status == :resolved && result.reason == :phase_predictions_distinguished
    @test !(question in settlement.after)
end

using TddESCat
using Test

const TC = TddESCat

function response_entry(step,action,frames)
    raw = TC.PublicObservation("phase-response-property","constructed-phase-response",frames,"NOT_FINISHED",
        0,1,action,[1,2,3,6],false)
    event = Dict("event_id"=>"phase-$step","before_ref"=>step==0 ? nothing : "phase-$(step-1)",
        "sequence"=>step+1,"response_blob"=>"response-$step","action"=>action,"completion"=>"confirmed",
        "command_ref"=>"command-$step")
    return (;event,observation=raw)
end

function observe_response!(agenda,before,after)
    effect = TC.observed_effects(before,after)
    return TC.observe_relations!(agenda,before,after,effect,nothing,NamedTuple[],nothing)
end

@testset "An ordinary phase read reuses its frozen interpretation (dynamic=$dynamic)" for dynamic in (false,true)
    frame=fill(0x00,8,8)
    raised=copy(frame)
    raised[3:4,3:4].=0x06
    response=[frame,raised,frame,raised,frame]
    reset=response_entry(0,Dict("id"=>0),[frame])
    first=response_entry(1,Dict("id"=>1),response)
    repeated=response_entry(2,Dict("id"=>1),response)
    distinguished=response_entry(3,Dict("id"=>2),response)
    ordinary=response_entry(4,Dict("id"=>3),response)
    unread=response_entry(4,Dict("id"=>3),[frame,frame])
    other=copy(raised)
    other[3:4,3:4].=0x09
    contrary=response_entry(4,Dict("id"=>3),[frame,other,frame,other,frame])
    agenda=TC.RelationAgenda()
    index=TC.DependencyIndex()

    function record(before,after,contracts=(),answers=Dict();dependency=index)
        TC.record_action_object!(dependency,before,after,TC.receipt_pattern(before,after),
            "decision-"*after.event["event_id"],(),contracts,answers;interpretation_reads=true,
            scoped_interpretations=dynamic,dynamic_interpretations=dynamic)
    end
    for (before,after) in ((reset,first),(first,repeated))
        observe_response!(agenda,before,after)
        record(before,after)
    end
    function freeze_ordinary(before,after)
        context=TC.relation_context(before.observation)
        reader=TC.phase_response_reader(agenda,before.observation,context;interpretation_index=index,
            dynamic_interpretations=dynamic)
        item=(;action=after.observation.action,reason="uncovered")
        phase_offer=only(TC.phase_response_experiments(agenda,before.observation,(;ranked=[item]),context;reader))
        candidates=TC.task_arbitration(item,nothing,nothing,[phase_offer],nothing;program=false,
            continuing_contact=false,conditional=false,object_probes=false,service=TC.ServiceRound(),
            compatible_service_votes=true)
        offer=only(p for p in candidates.candidates if p.reason=="test_phase_response")
        arbitration=TC.task_arbitration(item,nothing,nothing,nothing,nothing;program=false,
            continuing_contact=false,conditional=false,object_probes=false,service=TC.ServiceRound(),
            compatible_service_votes=true)
        attached=TC.attach_phase_response(arbitration,reader)
        @test attached.choice==arbitration.choice && attached.ranking_ready==arbitration.ranking_ready
        @test attached.phase_companion.question ∉ attached.ranking_ready
        @test get(attached.phase_companion,:action_object_read,nothing)==get(offer,:action_object_read,nothing)
        contracts=TC.freeze_question_contracts(attached,item,before.event["event_id"],(),nothing)
        result=TC.phase_response_readings(contracts,before.observation,after.observation,after.event,TC.receipt_pattern(before,after))
        return contracts,result
    end

    contracts,answers=freeze_ordinary(repeated,distinguished)
    established=record(repeated,distinguished,contracts,answers)
    @test isempty(established.interpretation_uses)
    observe_response!(agenda,repeated,distinguished)
    contracts,answers=freeze_ordinary(distinguished,ordinary)
    contract=only(c for c in contracts if hasproperty(c,:action_object_read))
    read=contract.action_object_read
    @test read.source==distinguished.event["event_id"]
    @test read.version==only(r.version for r in established.revisions if r.source==read.source)
    @test read.model.kind=="scene_invariant"
    wrong=[c.question==contract.question ? merge(c,(action_object_read=merge(read,(scope="foreign",)),)) : c
        for c in contracts]
    @test_throws ErrorException record(distinguished,ordinary,wrong,answers;dependency=deepcopy(index))

    missing=TC.phase_response_readings(contracts,distinguished.observation,unread.observation,unread.event,
        TC.receipt_pattern(distinguished,unread))
    partial=record(distinguished,unread,contracts,missing;dependency=deepcopy(index))
    @test isempty(partial.interpretation_uses)

    if dynamic
        q=contract.public_query
        distinction=q.distinction
        @test distinction.command==ordinary.event["action"] && distinction.phase==1
        @test distinction.point==Base.first(q.query.points) && Set([distinction.left,distinction.right])==Set([0,6])
        tampered=merge(contract,(public_query=merge(q,(distinction=merge(distinction,(phase=0,)),)),))
        @test_throws ErrorException TC.phase_response_readings([tampered],distinguished.observation,
            ordinary.observation,ordinary.event,TC.receipt_pattern(distinguished,ordinary))
        contrary_index=deepcopy(index)
        contrary_answers=TC.phase_response_readings(contracts,distinguished.observation,contrary.observation,
            contrary.event,TC.receipt_pattern(distinguished,contrary))
        refuted=record(distinguished,contrary,contracts,contrary_answers;dependency=contrary_index)
        refuted_use=only(refuted.interpretation_uses)
        revoked=only(w for r in refuted.revisions for w in get(r,:withdrawals,()))
        @test refuted_use.result=="refuted" && revoked.consumer==refuted_use.consumer
        @test refuted_use.consumer in contrary_index.invalid && read.version in contrary_index.invalid

        prior=TC.current_action_object_phase(index.owners[TC.action_object_owner(read.source)].origin,read.context,read.scope)
        alternate=only(model for model in prior.models if model.kind=="preceding_command")
        TC.register_consumer!(index,"preceding-reader",
            (;kind=:action_object_interpretation_read,read.version,model=alternate);reads=[read.version])
    end

    settled=record(distinguished,ordinary,contracts,answers)
    use=only(settled.interpretation_uses)
    @test use.result=="supported" && use.response_blob==ordinary.event["response_blob"]
    @test use.version==read.version && use.source==read.source
    if dynamic
        @test [w.consumer for r in settled.revisions for w in get(r,:withdrawals,())]==["preceding-reader"]
        @test "preceding-reader" in index.invalid
        @test use.consumer ∉ index.invalid && read.version ∉ index.invalid
        phase=TC.current_action_object_phase(index.owners[TC.action_object_owner(read.source)].origin,read.context,read.scope)
        @test phase.models==[read.model]
    else
        withdrawal=only(w for r in settled.revisions for w in get(r,:withdrawals,()))
        @test withdrawal.consumer==use.consumer && withdrawal.version==read.version
        @test withdrawal.withdrawn_at==ordinary.event["event_id"] && use.consumer in index.invalid
    end
end

@testset "Distinct commands with one common endpoint keep independent legal domains" begin
    frame = fill(0x00,8,8)
    changed = copy(frame)
    changed[3:4,3:4] .= 0x06
    transient = copy(frame)
    transient[3:4,3:4] .= 0x07
    reset = response_entry(0,Dict("id"=>0),[frame])
    left = response_entry(1,Dict("id"=>1),[changed])
    revisited = response_entry(2,Dict("id"=>6,"x"=>0,"y"=>0),[frame])
    right = response_entry(3,Dict("id"=>2),[transient,changed])
    current = response_entry(4,Dict("id"=>6,"x"=>0,"y"=>0),[frame])
    outside = response_entry(5,Dict("id"=>3),[changed])
    agenda = TC.RelationAgenda()
    observe_response!(agenda,reset,left)
    observe_response!(agenda,left,revisited)
    context = TC.relation_context(revisited.observation)
    decision = (ranked=[(action=outside.observation.action,)],)
    @test isempty(TC.phase_response_experiments(agenda,revisited.observation,decision,context))
    observe_response!(agenda,revisited,right)
    observe_response!(agenda,right,current)
    offer = only(TC.phase_response_experiments(agenda,current.observation,decision,context))
    q = offer.obligation.query
    @test length(q.response) == 1
    @test q.scope == TC.endpoint_phase_query(TC.receipt_pattern(reset,left)).scope
    @test q.scope == TC.endpoint_phase_query(TC.receipt_pattern(revisited,right)).scope
    @test Set(s.action for s in offer.obligation.sources) == Set([(1,-1,-1),(2,-1,-1)])
    @test all(s->first(s.action) in s.available,offer.obligation.sources)
    obligation = offer.obligation
    subject = (offer.intent,TC.action_key(offer.action),String[],String[],obligation)
    proposal = (;source=:relation,reason="test_phase_response",subject)
    query = TC.public_relation_question(proposal)
    @test query.window == :final
    c = (;public_query=query,before_ref=current.event["event_id"],action=offer.action)
    result = TC.phase_response_readings([c],current.observation,outside.observation,outside.event,
        TC.receipt_pattern(current,outside))[query.scope]
    @test result.status == :resolved && :refuted in getproperty.(result.observed.verdicts,:result)
    @test all(isnothing,TC.phase_pattern_values(nothing,q))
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

    reader = TC.phase_response_reader(agenda,b.observation,context)
    unused = reader(Dict("id"=>3))
    other_service = TC.ServiceRound()
    ordinary() = TC.task_arbitration(choice,nothing,nothing,[unused],nothing;program=false,
        continuing_contact=false,conditional=false,object_probes=false,service=other_service,
        compatible_service_votes=true)
    push!(other_service.remaining,ordinary().baseline.question)
    selected = ordinary()
    @test selected.choice.action == choice.action
    @test all(p->p.action!=selected.choice.action || p.reason!="test_phase_response",selected.candidates)
    attached = TC.attach_phase_response(selected,reader)
    @test attached.choice == selected.choice && attached.ranking_ready == selected.ranking_ready
    mate = attached.phase_companion
    @test mate.action == selected.choice.action && mate.question ∉ attached.ranking_ready
    @test !any(p->p.question==mate.question,attached.candidates)
    take = TC.freeze_question_contracts(attached,choice,b.event["event_id"],(),nothing)
    with_phase = only(c for c in take if c.question==mate.question)
    @test with_phase.public_query.action == choice.action && with_phase.public_query.scope == offer.obligation.scope
    phase_responses = TC.phase_response_readings(take,b.observation,alternate.observation,alternate.event,
        TC.receipt_pattern(b,alternate))
    shared = TC.settle_service!(other_service,merge(attached,(;contracts=take)),alternate.event;
        observations=(;public=(;event=alternate.event["event_id"],window=:final,phase_responses)))
    @test only(r for r in shared.questions if r.question==mate.question).reason==:phase_predictions_distinguished
    @test TC.attach_phase_response(arbitration,reader) === arbitration
end

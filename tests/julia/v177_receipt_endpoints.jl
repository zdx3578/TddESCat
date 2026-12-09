using Test, TddESCat
const T = TddESCat

function endpoint_entry(sequence, action, frames; level=0, reset=false)
    command=Dict("id"=>action)
    observation=T.PublicObservation("endpoint-test","endpoint-session",frames,"NOT_FINISHED",
        level,3,command,[1,2],reset)
    event=Dict("event_id"=>"receipt-$sequence","before_ref"=>sequence==1 ? nothing : "receipt-$(sequence-1)",
        "sequence"=>sequence,"response_blob"=>"response-$sequence","frame_count"=>length(frames),
        "command_ref"=>"command-$sequence","action"=>command,"completion"=>"confirmed")
    return (;observation,event)
end

@testset "Ordinary receipt consumers share original pre-action edits" begin
    base=fill(0x00,8,8)
    pulse=copy(base)
    pulse[2,3]=0x03
    pulse[5,4]=0x07
    prior=endpoint_entry(1,0,[base])
    receipt=endpoint_entry(2,1,[pulse,copy(pulse),base])
    choice=(;action=receipt.observation.action,source=:base,question=nothing,control=nothing)
    decision=Dict("receipt_endpoint_reuse_version"=>1)
    sealed=T.receipt_dispatch_inputs(decision,"decision",prior.event["event_id"],nothing,choice)
    @test sealed.decision_record["receipt_endpoint_reuse_version"]==1
    legacy=T.receipt_dispatch_inputs(Dict(),"old-decision",prior.event["event_id"],nothing,choice)
    @test !haskey(legacy.decision_record,"receipt_endpoint_reuse_version")
    regions=T.receipt_regions(receipt;previous=prior)
    effects=T.observed_effects(prior,receipt;after_regions=regions)
    pattern=regions.pattern
    @test effects.pattern === pattern
    adjacent=copy.([w.edits for w in pattern.windows])
    independent=[T.receipt_window(base,phase,:aligned).edits for phase in receipt.observation.frames]
    endpoint_view=T.receipt_endpoint_view(pattern;track_readers=true)
    @test isnothing(endpoint_view.edits)

    function observation(endpoint_view)
        return T.observe_relations!(T.RelationAgenda(),prior,receipt,effects,nothing,NamedTuple[],nothing;
            after_regions=regions,endpoint_view)
    end
    original=observation(nothing)
    shared=observation(endpoint_view)
    built=endpoint_view.edits
    @test built==independent && built[1]===built[2]
    @test shared.phase_response==original.phase_response
    @test shared.phase_response.final_recovery
    @test endpoint_view.readers==Set([:phase_response_summary])
    @test shared.residual_questions==original.residual_questions
    @test !isempty(shared.residual_questions)
    knowledge=T.OnlineKnowledge()
    sources=T.register_construction_source!(knowledge,shared,prior,receipt,effects,();endpoint_view)
    @test any(x->x.origin.reason==:returned_after_change,sources)

    query=T.recovering_phase_query(pattern)
    before,after=prior.observation,receipt.observation
    before_ref,action=prior.event["event_id"],after.action
    alternatives=[(;kind=:changed,version="phase-change",expected=query.response),
        (;kind=:held,version="phase-held",expected=fill(query.initial,length(query.response)))]
    public_query=(;kind=:phase_response_contrast,query.scope,before_ref,action,query,alternatives,
        previous=T.action_key(before.action),context=T.relation_context(before))
    contracts=[(;before_ref,action,question="ordered-response",public_query)]
    readings=T.phase_response_readings(contracts,before,after,receipt.event,pattern;endpoint_view)
    @test readings==T.phase_response_readings(contracts,before,after,receipt.event,pattern)
    @test only(values(readings)).observed.values==query.response
    original_object=T.record_action_object!(T.DependencyIndex(),prior,receipt,pattern,"decision",(),(),Dict())
    @test isnothing(T.receipt_endpoint_reuse(endpoint_view,shared.phase_response,original_object))
    object=T.record_action_object!(T.DependencyIndex(),prior,receipt,pattern,"decision",(),(),Dict();endpoint_view)
    @test object==original_object
    @test [p.from_before.changed for p in object.phases]==[2,2,0]
    reuse=T.receipt_endpoint_reuse(endpoint_view,shared.phase_response,object)
    @test reuse.event==receipt.event["event_id"] && reuse.before==prior.event["event_id"] && reuse.before_phase==0
    @test getproperty.(reuse.readers,:reader)==["phase_response_summary","action_object_observation"]
    @test all(r->r.proof==reuse.proof,reuse.readers)
    @test getproperty.(reuse.readers,:result)==[shared.phase_response.scope,T.semantic_hash(object.phases)]
    @test T.receipt_window_counts(pattern;include_edits=true,endpoint_view)==
        T.receipt_window_counts(pattern;include_edits=true)
    @test T.receipt_endpoint_edits(pattern,endpoint_view) === built
    @test [w.edits for w in pattern.windows]==adjacent
    original_source=T.consume_receipt_pattern(T.receipt_pattern(prior,receipt),prior,receipt)
    @test T.parse_json(T.JSON.json(T.consume_receipt_pattern(pattern,prior,receipt)))==T.parse_json(T.JSON.json(original_source))
    @test_throws ArgumentError T.receipt_endpoint_edits(T.receipt_pattern(prior,receipt),endpoint_view)

    single=T.receipt_pattern(prior,endpoint_entry(2,1,[pulse]))
    @test isnothing(T.receipt_endpoint_view(single))
    @test only(T.receipt_endpoint_edits(single,nothing)) === only(single.windows).edits
    for crossed in (endpoint_entry(2,1,[pulse,base];level=1),
                    endpoint_entry(2,0,[pulse,base];reset=true),
                    endpoint_entry(2,1,[zeros(UInt8,1,1),base]))
        old=T.receipt_pattern(prior,crossed)
        local_view=T.receipt_endpoint_view(old;track_readers=true)
        @test T.receipt_endpoint_edits(old,local_view)==T.receipt_endpoint_edits(old)
        @test all(isnothing,T.receipt_endpoint_edits(old,local_view))
        @test isnothing(T.phase_response_summary(old;endpoint_view=local_view))
        @test isempty(local_view.readers)
    end
end

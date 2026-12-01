using Test, TddESCat
const T = TddESCat
const SLOT_ACTION = Dict("id"=>3)
const POSITIONS = [(2,2),(5,2),(8,2),(11,2)]

function slot_scene(colors;noise=false,level=0,offset=(0,0))
    frame=zeros(UInt8,7,15)
    for ((x,y),color) in zip(POSITIONS,colors)
        isnothing(color) || (frame[y+1+offset[2],x+1+offset[1]]=color)
    end
    noise && (frame[6,15]=0x0f)
    return T.PublicObservation("endpoint unit","session",[frame],"NOT_FINISHED",level,2,SLOT_ACTION,[3,6],nothing)
end

groups(obs) = T.public_components(last(obs.frames))
function slot_step(agenda,before,after,previous,event,proposal=nothing)
    return T.observe_transitions!(agenda.transitions,before,after,event,previous,proposal,groups(before),groups(after))
end
function slot_trial(agenda,obs,before)
    proposal=T.bind_transition_trials(agenda,nothing,obs,SLOT_ACTION,groups(obs);before_ref=before)
    return proposal,only(t for t in proposal.transitions if t.expected.kind==:slot_transfer)
end
slot_check(result,trial) = only(r for r in result.checks if r.key==trial.key)
function slot_results(row)
    ports=Dict(q.query_ref=>q.operand[2] for q in row.queries if hasproperty(q,:slot))
    return Dict(ports[r.query_ref]=>r for r in row.slot_checks)
end

function slot_goal(index,color,obs)
    x,y=POSITIONS[index]
    condition=(;kind=:solid_rectangle,box=(x,y,x,y),color)
    return T.PublicPreparation("goal-"*string(index),obs.levels_completed,obs.available_actions,SLOT_ACTION,
        condition,["training"],nothing)
end

@testset "Slot transfers rebind their geometry and obtain local qualification" begin
    agenda = T.RelationAgenda()
    source = slot_scene([1,2,3,4])
    slot_step(agenda,source,slot_scene([2,1,4,3]),"source-before","source-confirmed")
    offset = (1,2)
    before = slot_scene([5,6,7,8];level=1,offset)
    after = slot_scene([6,5,8,7];level=1,offset)
    proposal, trial = slot_trial(agenda,before,"target-before")
    @test trial.transfer.source_level == 0
    @test trial.rebound.level == 0
    @test trial.expected.colors == [6,5,8,7]
    @test !trial.supported_here && all(!q.slot.qualified for q in trial.query_refs)
    @test trial.expected.ports[1].box == (3,4,3,4)
    row = slot_check(slot_step(agenda,before,after,"target-before","target-confirmed",proposal),trial)
    @test row.status == :established
    @test all(r.outcome == :supported for r in row.slot_checks)
    next = T.bind_transition_trials(agenda,nothing,before,SLOT_ACTION,groups(before);before_ref="new-attempt")
    locally_confirmed = only(t for t in next.transitions if t.key==trial.key)
    @test all(q.slot.qualified for q in locally_confirmed.query_refs)
end

@testset "Independent slot outputs retain their own confirmed evidence" begin
    agenda=T.RelationAgenda()
    original=slot_scene([1,2,3,4])
    slot_step(agenda,original,slot_scene([2,1,4,3]),"initial","training")
    before=slot_scene([5,6,7,8])
    failed=slot_scene([6,9,nothing,7])
    absent=slot_scene([6,nothing,nothing,7])
    ranked=[(;action=SLOT_ACTION,rank=(0,),reason="uncovered")]
    decision=(;ranked,groups=groups(before))
    offers(a,index,color)=T.endpoint_preparation_offers(slot_goal(index,color,before),a,before,decision,Int[])

    proposal,t=slot_trial(agenda,before,"partial-before")
    first_check=slot_check(slot_step(agenda,before,absent,"partial-before","partial",proposal),t)
    @test first_check.status==:unresolved
    @test Dict(i=>r.outcome for (i,r) in slot_results(first_check))==Dict(1=>:supported,2=>:unknown,3=>:unknown,4=>:supported)
    @test only(offers(agenda,1,6)).note["status"]=="ready"
    @test only(offers(agenda,2,5)).note["status"]=="experimental"

    proposal,t=slot_trial(agenda,before,"failure-before")
    row=slot_check(slot_step(agenda,before,failed,"failure-before","failure",proposal),t)
    @test row.status==:refuted && row.query_status==:refuted
    @test only(row.revision.refuted_queries)==slot_results(row)[2].query_ref
    @test Dict(i=>r.current for (i,r) in slot_results(row))==Dict(1=>:supported,2=>:withdrawn,3=>:unknown,4=>:supported)
    @test isempty(offers(agenda,2,5))
    @test only(offers(agenda,3,8)).note["status"]=="experimental"
    nearby=slot_scene([5,6,7,8];noise=true)
    @test !any(t->t.expected.kind==:slot_transfer,T.transition_trials(agenda.transitions,nearby,SLOT_ACTION,
        T.EndpointView(last(nearby.frames),groups(nearby)),T.relation_context(nearby)))

    mktempdir() do path
        store=T.RunStore(path)
        marker=Dict("event_id"=>"failure","sequence"=>5,"before_ref"=>"failure-before",
            "response_blob"=>T.content_hash(vec(last(failed.frames))))
        build=(;schema="independent-slot-feedback",julia=string(VERSION))
        T.atomic_json(T.store_path(store,"events","failure.json"),marker)
        T.checkpoint_cognition!(store,marker,(;agenda),build;epoch=T.CognitiveEpoch())
        events=[(;event=marker,observation=failed)]
        @test_throws "Cognitive checkpoint build differs" T.recover_cognition(store,events;build=(;schema="previous"))
        restored=T.recover_cognition(store,events;build,reuse_epoch=true)
        resumed=restored.owners["agenda"]
        @test resumed.transitions.candidates[t.key].slot_evidence==agenda.transitions.candidates[t.key].slot_evidence

        goal_offers=offers(resumed,1,6)
        function auction(service)
            T.task_arbitration(only(ranked),nothing,nothing,nothing,nothing;
                program=false,continuing_contact=false,conditional=false,object_probes=false,goal_offers,service)
        end
        service=T.ServiceRound()
        question=only(p.question for p in auction(service).candidates if p.source==:public_goal)
        push!(service.remaining,question)
        awarded=auction(service)
        item,note=awarded.goal_offer.item,awarded.goal_offer.note
        @test awarded.choice.control && awarded.choice.question==question
        proposal,t=slot_trial(resumed,before,"control-before")
        @test t.scope==:independent_slots && !t.joint_applicable && !t.supported_here
        @test "partial" in t.reads && "failure" in t.reads
        @test t.expected.ports[2].expected===nothing && t.expected.ports[3].expected==8
        relation=T.relation_task_record(proposal)
        adopted=T.adopted_control_proofs(awarded.choice,item,"control-before",note,relation)
        prediction=T.relation_prediction((;before_ref="control-before"),item,nothing,relation).payload
        proof=only(adopted)
        @test proof.operand[2]==1 && proof.slot.evidence.event=="partial" && proof.slot.qualified
        @test prediction["predicted_values"]["endpoint-slot-"*proof.query_ref]==proof.slot
        contracts=T.freeze_question_contracts(awarded,item,"control-before",adopted,relation)
        @test only(contracts).queries==[proof.query_ref]

        anchor=Dict("event_id"=>"control-before","sequence"=>6,"before_ref"=>"failure",
            "response_blob"=>T.content_hash(vec(last(before.frames))))
        T.atomic_json(T.store_path(store,"events","control-before.json"),anchor)
        command=Dict("command_id"=>"c000000007","adopted_proofs"=>adopted)
        bytes=T.JSON.json(Vector{UInt8},command)
        T.atomic_write(T.store_path(store,"decisions","c000000007.json"),bytes)
        ticket=(;proposal,contracts,decision_record=command,decision_sha256=T.content_hash(bytes))
        T.checkpoint_cognition!(store,anchor,(;agenda=resumed,ticket),build;epoch=restored.epoch)
        push!(events,(;event=anchor,observation=before))
        pending=T.recover_cognition(store,events;build)
        saved=pending.owners["ticket"]
        @test T.verify_cognitive_decision(store,saved)===nothing
        @test saved.proposal==proposal && saved.contracts==contracts
        resumed=pending.owners["agenda"]
        proposal=saved.proposal

        next=slot_scene([6,9,8,7])
        row=slot_check(slot_step(resumed,before,next,"control-before","control",proposal),t)
        by_ref=Dict(q.query_ref=>q for q in row.queries)
        @test row.query_status==:inapplicable && by_ref[proof.query_ref].agreement==:established
        @test slot_results(row)[2].current==:withdrawn && slot_results(row)[3].current==:supported
        goal=(;scope=note["goal"]["definition"],query_status=:preparation_observed)
        @test T.question_result(only(contracts),by_ref,(;goal))==(:resolved,:preparation_observed)
        delete!(by_ref,proof.query_ref)
        @test T.question_result(only(contracts),by_ref,(;goal))==(:pending,:awaiting_required_endpoint_outputs)
        @test only(offers(resumed,3,8)).note["status"]=="ready"

        proposal,t=slot_trial(resumed,before,"unknown-before")
        crossing=slot_scene([9,9,8,7];level=1)
        row=slot_check(slot_step(resumed,before,crossing,"unknown-before","advance",proposal),t)
        @test all(r->r.outcome==:unknown,values(slot_results(row)))
        @test only(offers(resumed,1,6)).note["status"]=="ready"
        proposal,t=slot_trial(resumed,before,"withdraw-before")
        negative=slot_scene([9,9,8,7])
        row=slot_check(slot_step(resumed,before,negative,"withdraw-before","withdraw",proposal),t)
        @test row.query_status==:inapplicable
        @test slot_results(row)[1].outcome==:refuted && slot_results(row)[1].current==:withdrawn
        @test isempty(offers(resumed,1,6)) && only(offers(resumed,4,7)).note["status"]=="ready"
    end
end

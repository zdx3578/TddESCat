using Test, TddESCat
const T=TddESCat
const ACTION=Dict("id"=>3)
const BOX_A=(2,2,4,3)
const BOX_B=(2,7,4,8)
const BOX_C=(10,7,12,8)

function scene(a,b,c;noise=false)
    frame=zeros(UInt8,12,19)
    for (box,edge) in zip((BOX_A,BOX_B,BOX_C),(a,b,c))
        isnothing(edge) && continue
        frame[box[2]+1:box[4]+1,box[1]+1:edge+1].=0x03
    end
    noise && (frame[12,19]=0x04)
    return T.PublicObservation("endpoint unit","session",[frame],"NOT_FINISHED",0,1,ACTION,[3],nothing)
end

function add_edge!(agenda,key,box,displacement;phase=0,supported=false)
    rule=T.EdgeDisplacement(0x03,3,T.mask_edge(box,3),displacement)
    memory=agenda.transitions
    memory.candidates[key]=T.TransitionCandidate(rule,T.TransitionCondition(),phase,key,["training"],
        Dict(),Dict(),Dict(),Set(),false,Set(),supported)
    T.index_transition!(memory,(0,3,"3"),key)
end

groups(obs)=T.public_components(last(obs.frames))
function dispatch(agenda,obs,service,before)
    ranked=[(;action=ACTION,rank=(0,),reason="uncovered")]
    decision=(;ranked,groups=groups(obs))
    context=T.relation_context(obs)
    offers=T.transition_experiments(agenda,obs,decision,context;service,before_ref=before)
    chosen=T.task_arbitration(only(ranked),nothing,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,endpoint=offers,service)
    relation=T.bind_transition_trials(agenda,chosen.relation_offer,obs,ACTION,decision.groups;
        before_ref=before,required_endpoint=:endpoint in chosen.sources)
    task=isnothing(relation) ? nothing : T.relation_task_record(relation)
    contracts=T.freeze_question_contracts(chosen,only(ranked),before,NamedTuple[],task)
    @test Set(c.question for c in contracts)==Set(chosen.served)
    return (;choice=chosen,relation,contracts)
end

function feedback!(agenda,service,packet,before,prior,after,event)
    result=T.observe_transitions!(agenda.transitions,before,after,event,prior,
        packet.relation,groups(before),groups(after))
    checked=[q for r in result.checks for q in r.queries]
    descriptor=Dict("action"=>ACTION,"completion"=>"confirmed","event_id"=>event,"before_ref"=>prior)
    settlement=T.settle_service!(service,merge(packet.choice,(;packet.contracts)),descriptor;checks=checked)
    return (;checked,settlement,descriptor)
end

@testset "One command settles each endpoint question against its own observed value" begin
    agenda=T.RelationAgenda()
    for (role,box,phase) in (("a",BOX_A,0),("b",BOX_B,0),("indexed",BOX_A,2))
        add_edge!(agenda,role*"-one",box,1;phase)
        add_edge!(agenda,role*"-two",box,2;phase)
    end
    add_edge!(agenda,"c-one",BOX_C,1)
    service=T.ServiceRound()
    before=scene(4,4,12)
    packet=dispatch(agenda,before,service,"initial")
    contracts=[c for c in packet.contracts if hasproperty(c,:observation)]
    @test length(contracts)==4
    @test length(unique(c.observation.variable for c in contracts))==4
    byvar=Dict(c.observation.variable=>c for c in contracts)
    a=T.edge_variable(BOX_A,3,3,-1)
    b=T.edge_variable(BOX_B,3,3,-1)
    indexed=T.edge_variable(BOX_A,3,3,1)
    c=T.edge_variable(BOX_C,3,3,-1)
    @test Set(p.value for p in byvar[a].observation.predictions)==Set([5,6])
    @test isempty(intersect(byvar[a].queries,byvar[indexed].queries))
    @test isempty(intersect(byvar[a].queries,byvar[b].queries))
    first=feedback!(agenda,service,packet,before,"initial",scene(5,nothing,12),"first-confirmed")
    rows=Dict(r.question=>r for r in first.settlement.questions)
    @test rows[byvar[a].question].reason==:distinguished_predictions
    @test rows[byvar[a].question].observed_value==5
    @test rows[byvar[c].question].reason==:checked_endpoint_prediction
    @test all(rows[byvar[v].question].status==:pending && rows[byvar[v].question].reason==:endpoint_unobserved
        for v in (b,indexed))
    answers=Dict(q.query_ref=>q for q in first.checked)
    @test all(answers[ref].observed_value==5 for ref in byvar[a].queries)
    @test Set(answers[ref].agreement for ref in byvar[a].queries)==Set([:established,:refuted])
    neither=Dict(ref=>merge(answers[ref],(observed_value=7,agreement=:refuted)) for ref in byvar[a].queries)
    @test T.question_result(byvar[a],neither,(;);event="first-confirmed")==(:pending,:no_competing_outcome)
    @test all(isnothing(answers[ref].observed_value) && answers[ref].agreement==:unresolved
        for v in (b,indexed) for ref in byvar[v].queries)
    duplicate=T.settle_service!(service,merge(packet.choice,(;packet.contracts)),first.descriptor;checks=first.checked)
    @test isempty(duplicate.questions) && length(service.receipts)==1

    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(service))))
    unchanged=dispatch(agenda,before,restored,"same-input")
    @test byvar[b].question in unchanged.choice.blocked
    @test unchanged.choice.endpoint_blocked[byvar[b].question]==:unchanged_endpoint_evidence
    add_edge!(agenda,"b-three",BOX_B,3)
    later=scene(4,4,12;noise=true)
    retry=dispatch(agenda,later,restored,"changed-input")
    @test byvar[b].question in retry.choice.served
    @test Set(length(x.queries) for x in retry.contracts if hasproperty(x,:observation) && x.observation.variable==b)==Set([2,3])
    second=feedback!(agenda,restored,retry,later,"changed-input",scene(5,5,12;noise=true),"second-confirmed")
    result=only(r for r in second.settlement.questions if r.question==byvar[b].question)
    @test result.status==:resolved && result.reason==:distinguished_predictions
    @test byvar[b].question ∉ keys(restored.pending) && length(restored.receipts)==2
end

@testset "Endpoint goal uses one sufficient proof and considers only competitors for that role" begin
    agenda=T.RelationAgenda()
    add_edge!(agenda,"a-proven",BOX_A,1;supported=true)
    add_edge!(agenda,"a-alternative-agrees",BOX_A,1)
    add_edge!(agenda,"b-unrelated",BOX_B,2)
    add_edge!(agenda,"a-intermediate",BOX_A,2;phase=2)
    before=scene(4,4,12)
    goal=T.PublicPreparation("goal",0,[3],ACTION,(;kind=:solid_rectangle,box=(2,2,5,3),color=3),["goal-origin"],nothing)
    ranked=[(;action=ACTION,rank=(0,),reason="uncovered")]
    decision=(;ranked,groups=groups(before))
    offers()=T.endpoint_preparation_offers(goal,agenda,before,decision,Int[])
    ready=only(offers())
    @test ready.note["status"]=="ready"
    @test only(ready.note["endpoint_queries"]).key=="a-proven"
    trial=T.bind_transition_trials(agenda,nothing,before,ACTION,decision.groups;before_ref="initial",required_endpoint=true)
    task=T.relation_task_record(trial)
    chosen=(;control=true,source=:public_goal,action=ACTION,question="goal-question")
    proof=only(T.adopted_control_proofs(chosen,ready.item,"initial",ready.note,task))
    @test proof.semantic_digest=="a-proven" && proof.operand[2]==BOX_A
    @test proof.variable==T.edge_variable(BOX_A,3,3,-1) && proof.predicted_value==5
    add_edge!(agenda,"a-conflicts",BOX_A,2)
    blocked=only(offers())
    @test blocked.note["status"]=="experimental"
    @test isempty(T.adopted_control_proofs(merge(chosen,(control=false,)),blocked.item,"initial",blocked.note,task))
end

@testset "Support membership observes its own phase without certifying a copied color" begin
    agenda=T.RelationAgenda()
    selector=T.support_selector("color")
    for (name,operation) in (("paint",("paint",0,0)),("copy",("copy",1,0))), phase in (0,1)
        key="$name-$phase"
        rule=T.SupportTransform(3,7,[selector],operation,false)
        agenda.transitions.candidates[key]=T.TransitionCandidate(rule,T.TransitionCondition(),phase,key,
            ["training"],Dict(),Dict(),Dict(),Set(),false,Set(),false)
        T.index_transition!(agenda.transitions,(0,3,"3"),key)
    end
    board(color)=UInt8[0 0 0 0; 0 color 5 0; 0 0 0 0]
    observe(frames)=T.PublicObservation("support-game","session",frames,"NOT_FINISHED",0,1,ACTION,[3],false)
    before=observe([board(3)])
    single=T.RelationAgenda()
    single.transitions.candidates["paint-0"]=agenda.transitions.candidates["paint-0"]
    T.index_transition!(single.transitions,(0,3,"3"),"paint-0")
    single_packet=dispatch(single,before,T.ServiceRound(),"single-before")
    single_observation=only(c.observation for c in single_packet.contracts if hasproperty(c,:observation))
    @test single_observation.predicate==:check_prediction && only(single_observation.predictions).value===true
    service=T.ServiceRound()
    packet=dispatch(agenda,before,service,"support-before")
    contracts=Dict(c.observation.variable=>c for c in packet.contracts if hasproperty(c,:observation))
    first_phase=T.support_variable(1,1,7,0)
    final_phase=T.support_variable(1,1,7,-1)
    @test Set(keys(contracts))==Set([first_phase,final_phase])
    @test all(Set(p.value for p in c.observation.predictions)==Set([true,false]) for c in values(contracts))
    @test isempty(intersect(contracts[first_phase].queries,contracts[final_phase].queries))
    checked=feedback!(agenda,service,packet,before,"support-before",observe([board(6),board(7)]),"support-after")
    by_question=Dict(r.question=>r for r in checked.settlement.questions)
    @test by_question[contracts[first_phase].question].observed_value===false
    @test by_question[contracts[final_phase].question].observed_value===true
    @test all(by_question[c.question].reason==:distinguished_predictions for c in values(contracts))
    @test all(q.raw_value==6 && q.agreement==:refuted for q in checked.checked if q.query_ref in contracts[first_phase].queries)
    @test T.support_observation(("pixel",1,1,0,7),5,-1)==
        (variable=T.support_variable(1,1,5,-1),predicted_value=false)
    @test isnothing(T.support_observation(("pixel",1,1,1,7),nothing,-1))
end

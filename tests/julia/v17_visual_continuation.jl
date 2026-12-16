using Test
using TddESCat

const T = TddESCat

function visual_frame(x)
    frame=fill(0x00,8,8)
    frame[7,7]=0x05
    frame[2,x+1]=0x07
    frame[2,x+2]=0x08
    return frame
end

function visual_observation(x,action)
    return T.PublicObservation("constructed-visual","constructed-session",[visual_frame(x)],"NOT_FINISHED",
        0,2,Dict("id"=>action),[1,2,3,4],false)
end

@testset "A spatial preparation reads and keeps its original confirmed landing" begin
    before,after,finish=visual_observation(1,2),visual_observation(2,1),visual_observation(3,1)
    control=T.VisualControl()
    control.field=T.VisualField(T.Window(6,6,1,1),0x00,1)
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x07),(1,0,0x08)]
    append!(spatial.role_reads,["source","old-prefix"])
    signal=T.VisualValue(1,1,0x0000000000000001,0x05)
    first_offer=(id=1,reason="experiment_on_unknown_visual_effect",role=(1,1),destination=(2,1),
        expected=signal,frontier=(4,1),reads=["source","old-prefix"],executes_contact=false)
    step=T.VisualStep((2,1),(3,1),signal,signal,1,(),nothing)
    cursor=T.VisualContinuation([step],first_offer.reason,first_offer.frontier,first_offer.reads,nothing,0)
    plan=T.freeze_visual_preparation(first_offer,cursor,control.field,spatial,before,"old-prefix")
    @test plan !== nothing
    ticket=(proposal=first_offer,continuation=cursor,preparation=plan)
    event=Dict("event_id"=>"landed","before_ref"=>"old-prefix","completion"=>"confirmed",
        "action"=>Dict("id"=>1),"response_blob"=>"real-landed-blob")
    visual=(actual=signal,point=(2,1),verdict="supported")
    movement=(after=(2,1),)
    boundary=T.receipt_query_boundary(before,after)
    proved=T.settle_visual_plan!(control,ticket,first_offer,after,movement,visual;event,boundary,preparation_version=1)
    @test proved.event=="landed" && proved.response=="real-landed-blob" && proved.landing==(2,1)
    @test control.continuation.confirmed_preparation==proved
    wire=T.parse_json(T.JSON.json(T.pack_cognition(control.continuation)))
    reconstructed=T.unpack_cognition(wire)
    @test reconstructed.confirmed_preparation==proved
    legacy=deepcopy(wire)
    pop!(legacy["nodes"][legacy["root"][2]][3])
    restored_legacy=T.unpack_cognition(legacy)
    @test restored_legacy.confirmed_preparation===nothing && length(restored_legacy.steps)==1
    @test restored_legacy.steps[1].to==step.to
    @test isnothing(T.settle_visual_plan!(control,ticket,nothing,after,movement,visual;event,boundary,preparation_version=1))
    @test isnothing(control.continuation)
    @test isnothing(T.settle_visual_plan!(control,ticket,first_offer,after,movement,nothing;event,boundary,preparation_version=1))
    @test isnothing(control.continuation)

    next_event=Dict("event_id"=>"second-landing","before_ref"=>"landed","action"=>Dict("id"=>1),
        "response_blob"=>"real-second-blob")
    proof=(;previous=proved,next=proved.next)
    contract=(question="next-role",visual_continuation=proof)
    answers=T.read_visual_continuations([contract],after,finish,next_event,T.receipt_query_boundary(after,finish))
    @test answers["next-role"].landing==(3,1) && answers["next-role"].status==:supported
    @test answers["next-role"].response=="real-second-blob"
    contrary=T.read_visual_continuations([contract],after,after,next_event,T.receipt_query_boundary(after,after))
    @test contrary["next-role"].status==:refuted

    last_step=T.VisualStep((2,1),(3,1),signal,nothing,1,(),:unknown)
    last=T.VisualContinuation([last_step],first_offer.reason,first_offer.frontier,first_offer.reads,nothing,0)
    @test isnothing(T.freeze_visual_preparation(first_offer,last,control.field,spatial,before,"old-prefix"))
    contact=(point=last_step.to,conditions=(judgment=:unknown,))
    planned_contact=T.VisualContinuation([last_step],first_offer.reason,last_step.to,first_offer.reads,contact,0)
    matching_offer=merge(first_offer,(frontier=last_step.to,))
    contact_plan=T.freeze_visual_preparation(matching_offer,planned_contact,control.field,spatial,before,"old-prefix")
    @test contact_plan!==nothing && !contact_plan.next.prepares && isnothing(contact_plan.next.signal_after)
end

@testset "A verified preparation may continue through an active ordinary round" begin
    act(id)=Dict("id"=>id)
    item=(action=act(4),reason="existing observation",unvisited=false)
    observation=(id=1,reason="experiment_on_unknown_visual_effect",role=(39,35),destination=(39,30),
        frontier=(34,15),executes_contact=false,effect_gain=0)
    preparation=(;previous=(event="physical-c14",),next=(action=act(1),before=(39,35),landing=(39,30),prepares=true))
    with_continuation=merge(observation,(visual_continuation=preparation,))
    same_command=(action=act(1),round=1,cursor=1,independent=true)
    scope=(before_ref="physical-c14",)
    common=(program=false,continuing_contact=false,conditional=false,object_probes=false,science_scope=scope)
    base=T.service_question_key(:base,(item.reason,T.action_key(item.action)))
    active=T.ServiceRound()
    push!(active.remaining,base)
    normal=T.task_arbitration(item,observation,nothing,nothing,same_command;common...,service=active)
    @test normal.choice.action==act(4)
    for candidate in (observation,merge(observation,(reason="experiment_on_contact_relation",)),
                      (id=1,reason="test_unbound_spatial_action",probe_scope="observed",frontier=(39,35)))
        start(;kwargs...)=T.task_arbitration(item,candidate,nothing,nothing,same_command;
            common...,spatial_start_version=1,kwargs...)
        opened=start(service=active)
        @test opened.choice.source==:spatial && opened.choice.action==act(1)
        @test opened.spatial_starts==[opened.choice.question]
        @test opened.choice.question in opened.ready && opened.choice.question in opened.served
        @test !opened.choice.control && isempty(opened.branch_continuations)
        @test isempty(start(confirmation=(action=act(4),origin="first")).spatial_starts)
    end
    @test isempty(T.task_arbitration(item,(id=1,reason="test_unbound_spatial_action",frontier=(9,4)),
        nothing,nothing,nothing;common...,service=active,spatial_start_version=1).spatial_starts)
    @test isempty(T.task_arbitration(item,with_continuation,nothing,nothing,same_command;
        common...,service=active,spatial_start_version=1).spatial_starts)
    point=observation.frontier
    failed=(;point,admitted=false,event="rejected",signature=1,proofs=[["rejected"]])
    conditions=(judgment=:unknown,signature=2,occurrences=[failed],sample_events=["rejected"],reads=["rejected"])
    contact=(;point,conditions,selected_at=scope.before_ref)
    retry=merge(observation,(;reason="experiment_on_contact_relation",reads=["rejected",scope.before_ref],contact))
    pending=(action=act(4),origin=scope.before_ref,question=:reproduce_response,mode=:sequential)
    dispatch(s=retry,c=pending,v=2)=T.task_arbitration(item,s,nothing,nothing,same_command;
        common...,confirmation=c,spatial_start_version=v)
    attempt=dispatch()
    @test dispatch(retry,pending,3).choice.source==:spatial
    @test attempt.choice.source==:spatial && !attempt.choice.control
    @test attempt.choice.contact_retry.source=="rejected"
    @test only(p.question for p in attempt.candidates if p.source==:repeat_confirmation) ∉ attempt.served
    @test isempty(dispatch(retry,pending,1).spatial_starts)
    for c in (merge(pending,(mode=:revisit,)),merge(pending,(origin="older",)),
              merge(pending,(question=:distinguish_history_response,)))
        @test isempty(dispatch(retry,c).spatial_starts)
    end
    for change in ((signature=1,),(judgment=:blocked,),(occurrences=[merge(failed,(admitted=true,))],),
                   (occurrences=[merge(failed,(point=(8,9),))],),(reads=String[],))
        altered=merge(retry,(contact=merge(contact,(conditions=merge(conditions,change),)),))
        @test isempty(dispatch(altered).spatial_starts)
    end
    resumed=T.task_arbitration(item,with_continuation,nothing,nothing,same_command;common...,service=active)
    @test resumed.choice.action==act(1)
    @test resumed.visual_continuations==[resumed.choice.question]
    @test resumed.visual_continuations==resumed.branch_continuations
    @test resumed.choice.control==false

    first=T.task_arbitration(item,with_continuation,nothing,nothing,same_command;common...)
    @test all(p.question in first.served for p in first.candidates if p.action==act(1) && p.ready)
    repeat=(action=act(4),origin="earlier")
    committed=T.task_arbitration(item,with_continuation,nothing,nothing,same_command;common...,confirmation=repeat)
    @test !isempty(committed.visual_continuations)
    # Ordinary rotation and other ready controls keep their original choice.
    before_commit=T.task_arbitration(item,observation,nothing,nothing,same_command;common...,confirmation=repeat)
    @test committed.choice.action==before_commit.choice.action
    same_repeat=merge(repeat,(action=act(1),))
    parallel=T.task_arbitration(item,with_continuation,nothing,nothing,same_command;common...,confirmation=same_repeat)
    @test parallel.choice.action==act(1)
    @test any(p.source==:repeat_confirmation && p.question in parallel.served for p in parallel.candidates)

    conditional=merge(common,(conditional=true,))
    held=T.task_arbitration(item,with_continuation,nothing,nothing,same_command;conditional...)
    original=T.task_arbitration(item,observation,nothing,nothing,same_command;conditional...)
    @test held.choice.action==original.choice.action
    @test any(p.source==:base && get(p,:conditional_control,false) for p in held.candidates)
    @test_throws ErrorException T.task_arbitration(item,
        merge(with_continuation,(executes_contact=true,)),nothing,nothing,same_command;common...)
end

@testset "The last observable frontier step retains unknown output and ordinary service" begin
    before,after,arrived=visual_observation(1,2),visual_observation(2,1),visual_observation(4,1)
    after.frames[1][2,5]=0x09
    arrived.frames[1][7,7]=0x06
    control=T.VisualControl()
    control.field=T.VisualField(T.Window(6,6,1,1),0x00,1)
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x07),(1,0,0x08)]
    append!(spatial.role_reads,["source","old-prefix"])
    spatial.floors[0x00]=1
    spatial.offsets[1]=Dict((2,0)=>["motion-source"])
    signal=T.VisualValue(1,1,0x0000000000000001,0x05)
    reason="experiment_on_unknown_visual_effect"
    action=Dict("id"=>1)
    model=(id=1,reason,role=(1,1),destination=(2,1),expected=signal,frontier=(4,1),
        reads=["source","old-prefix","motion-source"],executes_contact=false)
    step=T.VisualStep((2,1),(4,1),signal,nothing,1,(),nothing)
    cursor=T.VisualContinuation([step],reason,model.frontier,model.reads,nothing,0)
    @test isnothing(T.freeze_visual_preparation(model,cursor,control.field,spatial,before,"old-prefix"))
    prep=T.freeze_visual_preparation(model,cursor,control.field,spatial,before,"old-prefix";frontier_experiments=true)
    @test prep.next.observe_frontier && isnothing(prep.next.signal_after)

    offscreen=T.VisualStep(step.from,(8,1),signal,nothing,1,(),nothing)
    invalid=T.VisualContinuation([offscreen],reason,offscreen.to,model.reads,nothing,0)
    @test isnothing(T.freeze_visual_preparation(merge(model,(frontier=offscreen.to,)),invalid,control.field,
        spatial,before,"old-prefix";frontier_experiments=true))
    stranded=T.VisualStep(step.from,step.to,signal,nothing,6,(),nothing)
    missing=T.VisualContinuation([stranded],reason,step.to,model.reads,nothing,0)
    @test isnothing(T.freeze_visual_preparation(model,missing,control.field,spatial,before,"old-prefix";frontier_experiments=true))

    ticket=(proposal=model,continuation=cursor,preparation=prep)
    landed=Dict("event_id"=>"landed","before_ref"=>"old-prefix","completion"=>"confirmed",
        "action"=>action,"response_blob"=>"real-preparation")
    proved=T.settle_visual_plan!(control,ticket,model,after,(after=(2,1),),
        (actual=signal,verdict="supported");event=landed,boundary=T.receipt_query_boundary(before,after),preparation_version=2)
    @test proved.next==prep.next
    decision=(ranked=[(;action)],)
    resumed=T.peek_visual_plan(control,spatial,after,decision,"landed";preparation_version=2)
    @test resumed.proposal.visual_continuation.previous == proved
    @test resumed.proposal.destination == step.to && isnothing(resumed.proposal.expected)
    @test isnothing(resumed.continuation)
    interrupted=T.peek_visual_plan(control,spatial,after,decision,"different";preparation_version=2).proposal
    @test isnothing(interrupted) || !T.observes_visual_frontier(interrupted)

    scope=(before_ref="landed",)
    current=(action=Dict("id"=>4),reason="existing observation",unvisited=false)
    common=(program=false,continuing_contact=false,conditional=false,object_probes=false,science_scope=scope)
    service=T.ServiceRound()
    push!(service.remaining,T.service_question_key(:base,(current.reason,T.action_key(current.action))))
    arb=T.task_arbitration(current,resumed.proposal,nothing,nothing,nothing;common...,service)
    @test arb.choice.action==action && !arb.choice.control && arb.choice.contrast
    @test arb.visual_continuations==[arb.choice.question]
    contracts=T.freeze_question_contracts(arb,(;action,forecasts=()),"landed",(),nothing)
    question=only(c.question for c in contracts if hasproperty(c,:visual_continuation))
    event=Dict("event_id"=>"frontier","before_ref"=>"landed","action"=>action,"response_blob"=>"real-frontier",
        "completion"=>"confirmed")
    function read(response)
        return T.read_visual_continuations(contracts,after,response,event,T.receipt_query_boundary(after,response))
    end
    result=read(arrived)
    @test result[question].landing_status==:supported && result[question].status==:observed
    @test result[question].signal_change==:changed && result[question].public_outcome.levels_after==0
    settled=T.settle_service!(service,merge(arb,(;contracts)),event;observations=(visual_continuations=result,))
    @test only(row for row in settled.questions if row.question==question).reason==:visual_frontier_observed
    @test read(after)[question].landing_status==:refuted && read(after)[question].status==:refuted
    unread=visual_observation(4,1)
    unread.frames[1][7,7]=0x00
    @test read(unread)[question].landing_status==:supported && read(unread)[question].status==:unread
    finished=T.PublicObservation(after.game_id,after.guid,[zeros(UInt8,8,8)],"WIN",1,1,action,Int[],false)
    goal=read(finished)[question]
    @test goal.status==:boundary_observed && goal.public_outcome.advanced && goal.public_outcome.terminal
    @test isnothing(goal.landing) && isnothing(goal.signal)

    repeat=(action=current.action,origin="established")
    committed=T.task_arbitration(current,resumed.proposal,nothing,nothing,nothing;common...,confirmation=repeat)
    ordinary=Base.structdiff(resumed.proposal,(visual_continuation=nothing,))
    baseline=T.task_arbitration(current,ordinary,nothing,nothing,nothing;common...,confirmation=repeat)
    @test committed.choice.action==baseline.choice.action==current.action
end

@testset "最终接触行动前绑定角色，按落点独立结算" begin
    before=visual_observation(1,2)
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x07),(1,0,0x08)]
    append!(spatial.role_reads,["prior","moved"])
    step=(;id=1,reason="experiment_on_contact_relation",role=(1,1),destination=(2,1),
        frontier=(2,1),contact=(point=(2,1),),reads=["now","prior"],executes_contact=true)
    offer=T.scope_contact_probe(spatial,step,before)
    @test offer.reads==["prior","moved","now"]
    @test isnothing(T.spatial_control_use(nothing,spatial,offer,nothing,before))
    probe=T.spatial_probe_contract(spatial,offer,before,"now")
    @test probe.forecast.role_reads==spatial.role_reads
    @test probe.forecast.destination==step.frontier
    missed=T.spatial_probe_answer(probe,before,visual_observation(1,1))
    @test (missed.status,missed.reason)==(:resolved,:spatial_destination_refuted)
    @test missed.observed.final==probe.binding
    @test T.spatial_probe_answer(probe,before,visual_observation(2,1)).reason==:spatial_destination_supported
    @test_throws ErrorException T.spatial_probe_answer(probe,before,visual_observation(2,2))
    @test_throws ErrorException T.scope_contact_probe(spatial,merge(step,(role=(0,0),)),before)
    @test_throws ErrorException T.scope_contact_probe(spatial,merge(step,(destination=(5,7),)),before)
    preparation=merge(step,(executes_contact=false,))
    @test T.scope_contact_probe(spatial,preparation,before)===preparation
    @test T.scope_contact_probe(spatial,nothing,before)===nothing
end

@testset "复试需要同局同一角色站点和计划终端命令" begin
    obs=visual_observation(1,2)
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x07),(1,0,0x08)]
    append!(spatial.role_reads,["previous","motion"])
    field=T.VisualField(T.Window(6,6,1,1),0x00,1)
    value=T.visual_value(last(obs.frames),field)
    site=T.VisualSite(field,value,"site")
    point=(2,1)
    facts=T.ContactFacts([(point,site)],2)
    session=T.contact_session(obs)
    old=T.VisualValue(1,1,0x01,0x03)
    row=T.ContactSample(0,point,old,site,field,(1,1),3,:blocked,"prior","blocked",spatial.role,"motion",facts,"NOT_FINISHED",session)
    tested(action;group=session)=T.contact_observed([row],0,point,old,value;facts,action,session=group,role=spatial.role,site,field)
    @test tested(3) && !tested(1) && !tested(3;group=("constructed-visual","other"))
    fitted=T.fit_contact_guards([row])
    conditions=T.contact_conditions(fitted,T.contact_signature(value,value),facts,3)
    @test conditions.judgment==:unknown
    contact=(;point,conditions,site,field,context=value,progress=(action=3,),selected_at="paid")
    step=(;id=1,reason="experiment_on_contact_relation",role=(1,1),destination=(4,1),
        frontier=point,contact,reads=["paid";conditions.reads],executes_contact=false,terminal_contact_step=(action=3,))
    scope=(before_ref="paid",)
    bound=T.bind_contact_trial(spatial,step,obs)
    retry(s)=T.contact_retry_witness(s,scope;require_binding=true)
    @test retry(bound).sources==["blocked"] && retry(bound).terminal==3
    @test_throws ErrorException T.bind_contact_trial(spatial,merge(step,(reads=["stale"],)),obs)
    visual=T.VisualControl()
    path=T.VisualStep((1,1),point,value,nothing,3,(),:unknown)
    visual.continuation=T.VisualContinuation([path],step.reason,point,["original";conditions.reads],contact,0)
    refreshed=T.take_visual_step!(visual,(1,1);checked=["original"])
    @test count(==("paid"),refreshed.reads)==count(==("original"),refreshed.reads)==1
    @test refreshed.executes_contact && refreshed.contact==contact
    direct=T.bind_contact_trial(spatial,refreshed,obs)
    @test retry(direct).sources==["blocked"]
    next=T.visual_preparation_step(path)
    resumed=merge(direct,(visual_terminal_continuation=(;previous=(;event="paid",next),next),))
    @test isnothing(retry(resumed))
    @test isnothing(T.bind_contact_trial(spatial,merge(step,(terminal_contact_step=(action=1,),)),obs))
    for identity in ("other-role","other-level",nothing)
        modified=merge(only(conditions.occurrences),(binding=identity,))
        @test isnothing(retry(merge(bound,(contact=merge(contact,(conditions=merge(conditions,(occurrences=[modified],)),)),))))
    end
    terminal=merge(step,(id=3,reason="learned_visual_contact",executes_contact=true,destination=point))
    probe=T.spatial_probe_contract(spatial,T.bind_contact_trial(spatial,terminal,obs),obs,"paid")
    @test probe.forecast.destination==point && probe.action==Dict("id"=>3)
    @test isnothing(T.bind_contact_trial(spatial,merge(terminal,(contact=nothing,)),obs))
end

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

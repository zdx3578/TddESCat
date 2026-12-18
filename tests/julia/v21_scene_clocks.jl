using Test, TddESCat

@testset "同点周期冲突不能按字典顺序决定外观或生成控制" begin
    T=TddESCat
    a,b,plain=(0x01,0x00),(0x02,0x00),(0x00,0x00)
    point=(4,1)
    first=(basis=:movement,positions=[(2,1),point],reads=["left","shared"])
    second=(basis=:action,positions=[(6,1),point],reads=["right","shared"])
    expected=["left","right","shared"]
    for order in ((a=>first,b=>second),(b=>second,a=>first))
        clock=(moving=Dict(order),action_offset=0)
        conflict=T.timed_patch(clock,plain,point,1,plain)
        @test conflict.status==:collision && isempty(conflict.patch)
        @test conflict.matches==[a,b] && conflict.reads==expected
        @test T.timed_patch(clock,plain,point,0,plain;action_phase=1).patch==b
        @test T.timed_patch(clock,plain,point,1,plain;action_phase=0).patch==a
        gone=T.timed_patch(clock,a,point,0,plain)
        @test gone.patch==plain && gone.reads==["left","shared"]
    end
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x07),(1,0,0x08)]
    spatial.floors[0x00]=1
    spatial.offsets[1]=Dict((2,0)=>["motion"])
    control=T.VisualControl()
    scene=control.scene
    samples(path,label)=Dict(i=>T.LandmarkObservation(path[mod(i,2)+1],"$label-$i") for i in 0:3)
    scene.sightings[a]=samples(first.positions,"moves")
    scene.action_sightings[a]=samples(first.positions,"actions")
    same=T.scene_clock(scene,spatial)
    stable=T.timed_patch(same,plain,point,1,plain)
    @test stable.patch==a && stable.status==:resolved
    @test Set(stable.reads)==Set("$label-$i" for label in ("moves","actions") for i in 0:2)
    @test T.visual_phase(same,(0,0),true)==(1,1)
    @test T.visual_phase(same,(0,0),false)==(0,1)
    diverged=T.timed_patch(same,plain,point,0,plain;action_phase=1)
    @test diverged.status==:clock_unresolved && isempty(diverged.patch)
    @test T.timed_patch(same,plain,(5,1),0,plain;action_phase=1).status==:resolved
    signal=T.VisualValue(1,1,0x01,0x05)
    changed=T.VisualValue(1,1,0x01,0x06)
    contact=T.VisualTransition(signal,changed,"contact")
    push!(control.contacts,T.VisualContact(point,1,1,plain,contact))
    good=T.learned_visual_transitions(control,same,spatial)
    @test Set(T.visual_prediction(good,a,signal).reads)==Set(["contact";stable.reads])
    wire(x)=T.parse_json(T.JSON.json(T.pack_cognition(x)))
    saved=T.unpack_cognition(wire(good))
    @test T.visual_prediction(saved,a,signal)==T.visual_prediction(good,a,signal)
    old=wire(contact)
    pop!(old["nodes"][old["root"][2]][3])
    @test T.unpack_cognition(old)==contact
    scene.sightings[b]=samples(second.positions,"others")
    scene.action_sightings[b]=samples(second.positions,"others")
    both=T.scene_clock(scene,spatial)
    @test isempty(T.learned_visual_transitions(control,both,spatial))
    @test isempty(T.learned_visual_transitions(control,T.scene_clock(T.unpack_cognition(wire(scene)),spatial),spatial))
    # The visible frontier would normally allow an unknown output. An
    # incompatible timed prediction must invalidate this cursor as well.
    frame=zeros(UInt8,8,8)
    frame[2,3:4]=[0x07,0x08]
    frame[2,5]=0x09
    function retry(steps)
        control.continuation=T.VisualContinuation(steps,"experiment_on_unknown_visual_effect",
            point,["prior"],nothing,0)
        T.revalidate_visual_step!(control,spatial,frame,steps[1].from,signal,(),
            Dict(1=>((2,0),["motion"])),0x00,T.Pixel[],both,Dict(),nothing,nothing,
            (previous_action=2,),0,"new",(;),"test")
    end
    step=T.VisualStep((2,1),point,signal,nothing,1,(),nothing)
    @test isnothing(retry([step])) && isnothing(control.continuation)
    scene.tick=scene.confirmed_actions=1
    earlier=T.VisualStep((0,1),(2,1),signal,signal,1,(),nothing)
    @test isnothing(retry([earlier,step])) && isnothing(control.continuation)
    T.begin_visual_level!(control,spatial)
    @test isempty(control.changes)
end

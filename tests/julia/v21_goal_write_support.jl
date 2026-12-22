using Test, TddESCat

@testset "以实际可写范围排除无关目标，保留未绑定与重叠写入" begin
    T=TddESCat
    goal(c)=T.PublicPreparation("need",0,[1],Dict("id"=>1),c,["e"],nothing)
    marked=(kind=:joint_public_rows,rows=[(0,0,2),(1,0,2),(0,0,2)])
    before=zeros(UInt8,3,4)
    before[1,1]=1
    function bound(moving,fixed=T.PixelChange[];effects=[],meters=(),frame=before,complete=true)
        patch=T.FramePatch(size(frame),moving,fixed)
        model=(;rule=(;patch,effects),condition=(;complete,))
        T.pixel_producer_capacity(model,frame,meters)
    end
    writes=T.necessary_goal_writes(goal(marked),before)
    @test writes==[(0,0,2),(1,0,2)]
    @test isnothing(T.necessary_goal_writes(goal((kind=:solid_rectangle,box=(-1,0,1,0),color=2)),before))
    @test isnothing(T.necessary_goal_writes(goal((kind=:observed_context,)),before))
    @test isnothing(T.necessary_goal_writes(goal((kind=:joint_public_rows,rows=[(8,0,1)])),before))
    @test T.necessary_goal_writes(goal((kind=:solid_rectangle,box=(0,0,1,0),color=2)),before)==writes
    @test T.necessary_goal_writes(goal((kind=:role_output,role=marked.rows)),before)==writes
    @test isempty(T.necessary_goal_writes(goal((kind=:other,)),before))
    @test isnothing(bound([],[(0,0,0,2)]))
    @test isnothing(bound([],[(0,0,1,2)];complete=false))
    @test !T.can_supply_goal(bound([(5,7,0,2),(6,7,0,2)]),writes,before)
    @test T.can_supply_goal(bound([(5,7,1,2),(6,7,0,2)]),writes,before)
    @test T.can_supply_goal(bound([(0,0,0,2)],[(0,0,1,2)]),writes,before)
    @test !T.can_supply_goal(bound([(0,0,0,2)],[(1,0,0,2)]),writes,before)
    @test !T.can_supply_goal(bound([(0,0,0,2)]),T.ColorCell[(1,0,2),(2,0,2)],before)
    meter(x)=T.MeterBinding(T.MeterFace(T.Window(x,0,2,1),2,7,"m"),0,false,"calibration")
    effects=[(;family=:measurement,measurement=meter(1))]
    @test isnothing(bound([],[];effects))
    @test T.can_supply_goal(bound([],[];effects,meters=[meter(0)]),writes,before)
    @test !T.can_supply_goal(bound([],[];effects,meters=[meter(2)]),writes,before)
    @test T.can_supply_goal(bound([],[(0,0,1,2)];effects,meters=[meter(1)]),writes,before)
    @test !T.can_supply_goal(bound([],[];effects,meters=[meter(0)]),[(1,0,1)],before)
    # Constructive witnesses on all binary before/after rows. Neither
    # disjoint fixed writes nor moving cells may be lost by pruning.
    for old in 0:7, new in 0:7, mask in 0:7
        frame=reshape(digits(UInt8,old;base=2,pad=3),1,3)
        out=digits(UInt8,new;base=2,pad=3)
        moving,fixed=T.PixelChange[],T.PixelChange[]
        for i in 1:3
            out[i]==frame[i] && continue
            shift=iszero(mask & (1<<(i-1))) ? 0 : 2
            push!(shift==0 ? fixed : moving,(i-1-shift,0,frame[i],out[i]))
        end
        rows=[(i-1,0,out[i]) for i in 1:3]
        needed=T.necessary_goal_writes(goal((kind=:joint_public_rows,rows=rows)),frame)
        @test T.can_supply_goal(bound(moving,fixed;frame),needed,frame)
    end
end

@testset "像素倒推保留有效门控、来源与动作，已满足及不可达目标各自结算" begin
    T=TddESCat
    frame=zeros(UInt8,4,5)
    frame[2,2]=3
    role=only(filter(g->length(g)==1,T.public_components(frame)))
    paint=T.EffectModel(:pigment,T.shape_template(role),(1,1),[3,4],T.ColorCell[],false)
    patch=T.FramePatch(size(frame),[],[(1,1,3,4)])
    rule=T.JointMechanism("repaint",1,[paint],String[],"training",[],[],[],nothing,patch)
    guard=T.GuardSearch(T.MotionPredicate[T.HistorySuffix([1,2])],["training"],String[],String[],true,true,1)
    knowledge=T.OnlineKnowledge()
    push!(knowledge.active,T.ActiveMechanism(rule,guard,String[],String[]))
    obs=T.PublicObservation("paint","s",[frame],"NOT_FINISHED",0,1,Dict("id"=>2),[1,2],false)
    goal(x,c)=T.PublicPreparation("target-$x-$c",0,[1,2],Dict("id"=>2),
        (kind=:solid_rectangle,box=(x,1,x,1),color=c),["training"],nothing)
    goals=[goal(1,3),goal(1,4),goal(3,4),goal(1,7)]
    run(screen)=T.goal_producer_batch(knowledge,goals,obs,[3,2],0,();screen)
    old,bounded=run(false),run(true)
    @test old==bounded
    @test length.(getproperty.(bounded,:needs))==[0,1,0,0]
    if !isempty(bounded[2].needs)
        proof=only(bounded[2].needs)
        @test proof.truth==T.disproven && proof.action==Dict("id"=>1)
        @test proof.establishes==[:preparation] && "training" in proof.reads
    end
end

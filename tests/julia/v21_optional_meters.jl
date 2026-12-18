using Test,TddESCat

@testset "普通学习未启用空间控制时仍推进数值构造" begin
    T=TddESCat
    k=T.OnlineKnowledge()
    rows=[(;before=x,after=x-1,event="e$x") for x in 1:5]
    port=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[2,1],T.ColorCell[],false,
        nothing,T.CountDomain(),rows)
    rule=T.JointMechanism("test",1,[port],String[],"e1",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
    guard=T.GuardSearch(T.MotionPredicate[],["e1"],String[],String[],true,true,1)
    push!(k.active,T.ActiveMechanism(rule,guard,String[],String[]))
    k.observed_conditions["observation"]=deepcopy(only(k.active))
    active_cursor()=only(only(k.active).rule.effects).numeric.cursor
    observed_cursor()=only(k.observed_conditions["observation"].rule.effects).numeric.cursor
    base=active_cursor()
    T.continue_numeric_construction!(k,12,nothing)
    @test active_cursor()==observed_cursor()==base+6
    @test Set(k.numeric_rotation)==Set([(:active,"test",1),(:observed,"observation",1)])
    @test port.numeric.cursor==base

    visual=T.VisualControl()
    binding=T.MeterBinding(T.MeterFace(T.Window(0,0,5,1),UInt8(1),UInt8(2),"seen"),
        UInt8(0),false,"calibrated")
    meter=T.VisualMeterUse(binding)
    visual.meters[T.meter_identity(binding)]=meter
    for row in rows
        T.record_meter_transition!(meter.dynamics,1,(),true,true,row.before,row.after,row.event)
    end
    from=meter.dynamics.frontiers[1].cursor
    T.continue_numeric_construction!(k,12,visual)
    @test active_cursor()==observed_cursor()==base+10
    @test meter.dynamics.frontiers[1].cursor==from+4
    @test length(k.numeric_rotation)==3
    T.continue_numeric_construction!(k,4,nothing)
    @test active_cursor()==observed_cursor()==base+12
    @test meter.dynamics.frontiers[1].cursor==from+4
    @test length(k.numeric_rotation)==2
end

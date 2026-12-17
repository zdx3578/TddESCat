using Test, TddESCat

@testset "跨尝试资源假设仅服务于空间实验" begin
    T=TddESCat
    spatial=T.SpatialLearning()
    spatial.role=T.ColorCell[(0,0,0x07),(1,0,0x08)]
    function scene(value;pos=4,other=0x03)
        f=fill(UInt8(2),9,10)
        f[3,3:7].=0x00
        f[3,3:2+value].=0x01
        f[7,pos:pos+1].=[0x07,0x08]
        f[9,10]=other
        return f
    end
    control=T.VisualControl()
    function evidence(label)
        b=T.MeterBinding(T.MeterFace(T.Window(2,2,5,1),0x01,0x02,label),0x00,false,label)
        use=T.VisualMeterUse(b)
        control.meters[T.meter_identity(b)]=use
        return use.dynamics.local_rows
    end
    start=scene(5)
    a=evidence("original")
    b=evidence("next")
    push!(a,T.MeterTransition(1,(),false,true,5,4,"e1"))
    @test isnothing(T.experimental_budget(control,start))
    push!(b,T.MeterTransition(2,(),false,true,4,3,"e2"))
    patch=(0x01,0x02)
    push!(b,T.MeterTransition(2,patch,false,true,3,5,"e3"))
    model=T.experimental_budget(control,start)
    @test model.experimental && only(model.scopes).rate==1
    @test Set(only(model.scopes).reads)==Set(["e1","e2","e3"])
    @test isempty(T.visual_meter_model(control).scopes)
    @test T.visual_attempt_boundary(control,spatial,start,scene(0;pos=5),scene(5;other=0x04))
    @test !T.visual_attempt_boundary(control,spatial,start,scene(1),scene(5))
    @test !T.visual_attempt_boundary(control,spatial,start,scene(0),scene(5;pos=5))
    @test !T.visual_attempt_boundary(control,spatial,start,scene(0),scene(4))
    r=T.resource_readings(model,scene(2))
    @test T.resource_rank(T.visual_meter_prediction(control,model,1,patch,r,false).value)==5
    @test T.resource_rank(T.visual_meter_prediction(control,model,1,patch,r,true).value)==1
    @test isnothing(T.visual_meter_prediction(control,model,1,patch,(("other",(3,)),),false))
    @test isnothing(T.visual_meter_prediction(control,model,1,patch,T.resource_readings(model,scene(0)),false))
    push!(b,T.MeterTransition(2,patch,false,true,2,4,"e4"))
    @test isempty(T.experimental_budget(control,start).gains)
    push!(a,T.MeterTransition(1,(),false,true,5,3,"e5"))
    @test isnothing(T.experimental_budget(control,start))
    labels=Dict{Tuple,Vector{Tuple{Tuple,Int}}}()
    @test T.retain_budget_route!(labels,(1,),((1,2),),3)
    @test !T.retain_budget_route!(labels,(1,),((1,2),(2,3)),2)
    @test T.retain_budget_route!(labels,(1,),((2,3),),2)
    @test T.retain_budget_route!(labels,(1,),(),4)
    @test length(labels[(1,)])==1
    @test T.retain_budget_route!(labels,(2,),(),1)
end

@testset "终态只返回公开回执，终态之后不再请求命令" begin
    T=TddESCat
    obs=Dict("game_id"=>"public","guid"=>"g","levels_completed"=>1,"win_levels"=>1,
        "action_input"=>Dict("id"=>0),"frame"=>[[[2,3],[3,4]]],"available_actions"=>Int[],"state"=>"WIN")
    raw=T.JSON.json(obs)
    bytes=string(ncodeunits(raw),"\n",raw)
    input=IOBuffer(bytes*bytes)
    output=IOBuffer()
    T.run_spatial_session("public",input,output)
    terminal=T.parse_json(String(take!(output)))
    @test terminal["state"]=="WIN" && !haskey(terminal,"id")
    @test read(input,String)==bytes
    @test_throws Exception T.run_spatial_session("other",IOBuffer(bytes),IOBuffer())
end

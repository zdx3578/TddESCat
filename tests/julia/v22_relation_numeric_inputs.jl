using TddESCat, Test

@testset "关系提议复用同幅观测的物理读数，行动和历史逐次计算" begin
    T=TddESCat
    meter=T.MeterBinding(T.MeterFace(T.Window(2,2,10,2),0x05,0x00,"initial"),0x02,false,"calibrated")
    frame=zeros(UInt8,20,20)
    frame[3:4,3:12].=0x05
    @test T.render_meter!(frame,meter,3)
    frame[16:17,3:5].=0x05
    groups=T.public_components(frame)
    meters=[meter]
    cache=T.RelationNumericInputs()
    read_scene()=T.relation_numeric_scene!(cache,frame,groups,meters)
    scene=read_scene()
    @test scene===read_scene()
    @test scene.observed==T.group_by_shape(groups)
    template=T.ColorCell[(x,y,0x05) for x in 0:2 for y in 0:1]
    language=Dict("shape"=>(;template))
    for domain in (T.CountDomain(),T.CountDomain(meters),T.CountDomain(T.MeterBinding[],true))
        for key in (template,T.ColorCell[(0,0,0x03)])
            fresh()=T.discrete_members(domain,key,frame,groups,meters)
            actual=T.discrete_members(domain,key,frame,groups,meters;observed=scene.observed)
            @test actual==fresh()
            isnothing(actual) && continue
            @test actual!==get(scene.observed,key,nothing)
            for family in (:count,:measurement), command in (1,6), history in ([2],[3])
                action=Dict("id"=>command,"x"=>2,"y"=>15)
                state(s)=T.bound_numeric_state(3,family,frame,groups,actual,action;
                    meters,history,language,relation_scene=s)
                @test state(scene)==state(nothing)
                @test state(scene).features!==state(scene).features
            end
        end
    end
    for change in (() -> (groups[1]=copy(groups[1])),() -> reverse!(groups),
                   () -> (groups[1][1]=(1,1,0x04)),() -> (frame[1,1]=0x03),() -> empty!(meters))
        previous=read_scene()
        change()
        updated=read_scene()
        @test updated!==previous
        @test updated===read_scene()
        @test updated.observed==T.group_by_shape(groups)
        @test updated.readings==T.meter_role_projection(frame,groups,meters).readings
    end
end

@testset "相同表达式仅复用排序文本，保留每次证据和稳定次序" begin
    T=TddESCat
    spellings=T.RelationNumericInputs().spellings
    makeimage(port,guard,id)=(;expression=(;code="f",ports=(port,),guard),reads=[id])
    images=[makeimage("a",(),1),makeimage("b",(),2),makeimage("a",(),3),
        makeimage("a",(("quoted \"word\"",1),),4),makeimage("“b”",(),5)]
    for original in (images,reverse(images))
        sorted=T.sort_numeric_images(original,nothing,spellings)
        @test sorted==T.sort_numeric_images(original)
        @test length(spellings)==4
        @test all(row->any(r->r.reads===row.reads,original),sorted)
    end
end

using Test, TddESCat

@testset "按目标和已有行唤醒角色算式，缺失与零值反例各自保留" begin
    T=TddESCat
    function prepared()
        f=T.ScalarFrontier()
        f.role_language["r"]=(;parent="rule",template=T.ColorCell[(0,0,0x02)],reads=["before","introduced"])
        return f
    end
    function add!(f,e,x,y,r;prior=0)
        slots=Dict(k=>0 for k in T.COMPONENT_COUNT_FEATURES)
        isnothing(r) || (slots["r"]=r)
        features=merge(copy(slots),Dict("role-members"=>x,"value"=>x,"previous-public-action"=>prior))
        T.observe_numeric!(f,e,x,y,(;slots,features);reads=[e],guard_input=(instance="target",meters=()))
    end
    rk=(T.ScalarProgram(big(0),("r",)),())
    plus=(T.ScalarProgram(big(4),("","r")),())
    minus=(T.ScalarProgram(big(5),("","r")),())
    Base.ScopedValues.with(T.NUMERIC_ROLE_DEMAND=>true,T.NUMERIC_RELEVANCE=>true,T.NUMERIC_GUARD_COVER=>true) do
        f=prepared()
        add!(f,"missing",1,nothing,nothing)
        add!(f,"nonzero",1,6,2)
        @test f.slots==["r"]
        @test !any(k->haskey(f.claims,k),(rk,plus,minus))
        add!(f,"sum",2,4,2)
        @test f.claims[plus].answers==Dict("missing"=>:unresolved,"nonzero"=>:counterexample,"sum"=>:positive)
        @test !haskey(f.claims,rk) && !haskey(f.claims,minus)
        add!(f,"copy",4,3,3)
        @test haskey(f.claims,rk) && !haskey(f.claims,minus)
        add!(f,"sub",5,2,3)
        @test f.claims[minus].answers["sub"]==:positive
        @test length(f.claims[minus].answers)==5
        for observed in (true,false)
            g=prepared()
            zero=()->add!(g,"zero",0,0,0;prior=2)
            absent=()->add!(g,"counter",0,0,1;prior=4)
            observed ? (absent();zero()) : (zero();absent())
            for key in (rk,plus,minus)
                @test g.claims[key].answers==Dict("zero"=>:positive,"counter"=>:counterexample)
            end
            restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
            for h in (g,restored)
                request=(rk[1],(("previous-public-action",2),))
                @test h.claims[request].answers["zero"]==:positive
                @test T.scalar_value(rk[1],0,Dict("r"=>1))==1
                add!(h,"split",0,0,1;prior=2)
                @test h.claims[request].answers["split"]==:counterexample
                @test h.claims[request].answers["zero"]==:positive
            end
            @test g.claims==restored.claims
        end
        h=prepared()
        add!(h,"first",0,1,0)
        add!(h,"second",1,0,1)
        @test T.count_member_identity(h)
        @test ("role-members",0) in h.literals
        @test all(k->length(k[2])!=1 || first(only(k[2]))!="role-members",keys(h.claims))
        @test haskey(h.claims,(T.ScalarProgram(1),(("value",1),)))
        for code in 0:110,x in (nothing,0,1,2,17)
            old=T.ScalarProgram(code)
            new=T.ScalarProgram(T.count_program_code(h,old.code))
            @test isequal(T.scalar_value(old,x),T.scalar_value(new,x))
        end
        @test T.count_program_code(h,big(4))==4
        @test T.count_program_code(h,big(6))==6
        T.advance_numeric!(h,25)
        @test all(t->!isempty(t.ports) || t.code ∉ (3,7,8,10,11,12,13,14,15,16,18,19,20),h.terms)
    end
end

@testset "计量读数与完整形状共享物理投影，重复、重绑和缺读不串证" begin
    T=TddESCat
    b=T.Window(2,2,10,2)
    meter=T.MeterBinding(T.MeterFace(b,0x05,0x00,"init"),0x02,false,"calibrated")
    frame=zeros(UInt8,20,20);frame[3:4,3:12].=0x05
    @test T.render_meter!(frame,meter,3)
    template=T.ColorCell[(x,y,0x05) for x in 0:2 for y in 0:1]
    model=T.EffectModel(:count,template,nothing,[0],T.ColorCell[],false,nothing,T.CountDomain(T.MeterBinding[],true))
    masked=T.EffectModel(:count,template,nothing,[0],T.ColorCell[],false,nothing,T.CountDomain([meter]))
    cache=IdDict{Any,Any}()
    Base.ScopedValues.with(T.NUMERIC_ROLE_DEMAND=>true,T.NUMERIC_TRIAL_PROJECTIONS=>cache) do
        function read(frame,meters,model)
            view=T.numeric_training_view(frame,meters)
            actual=T.numeric_operand(model,frame,view.groups,meters;projection=view.projection)
            @test actual==T.numeric_operand(model,frame,T.public_components(frame),meters)
            return actual,view.projection
        end
        a,plan=read(frame,[meter],model)
        @test a.value==1 && last(plan.templates[template])
        @test last(read(frame,[meter],model))===plan
        frame[15:16,3:5].=0x05
        c,other=read(frame,[meter],model)
        @test c.value==2 && other!==plan
        @test first(read(frame,[meter],masked)).value==1
        @test first(read(frame,[],masked))===nothing
        @test first(read(frame,[],model)).value==2
        @test last(read(copy(frame),[meter],model))!==other
    end
end

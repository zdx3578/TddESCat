using Test,TddESCat

@testset "多件同形的整组平移只预测占用和底色，重叠位置也要核验" begin
    T=TddESCat
    viewof(f)=T.EndpointView(f,T.public_components(f))
    function sample(x,y)
        f=fill(UInt8(5),10,12)
        f[y:y+3,x].=9
        f[y:y+3,x+5].=9
        f[y+1,x+2]=2
        return viewof(f)
    end
    before=sample(2,3)
    after=sample(2,2)
    layer=T.synthesize_effect_programs(before,after)
    joint=only(j for j in layer.compositions if first(first(j.parts).selectors).kind=="group_translation")
    term=only(first(joint.parts).selectors)
    @test (term.dx,term.dy)==(0,-1)
    @test isempty(layer.uncovered)
    @test length(term.roles)==2 && sort!(length.(getproperty.(term.roles,:offsets)))==[1,2]
    @test term.fill_color==5 && (9,9) in term.writes
    @test T.translation_contract(joint,term)
    @test !T.translation_contract(T.JointSupportTransform(joint.parts[1:end-1]),term)
    c,d=sample(4,6),sample(4,5)
    input=T.endpoint_input(joint,c,(3,2))
    claim=T.endpoint_expectation(joint,input,c,(3,2))
    @test claim.known==claim.total==12
    @test length(T.residual_image_cells(joint,claim))==12
    @test T.endpoint_agreement(joint,claim,c,d).status==:established
    wrong=copy(d.frame)
    wrong[6,4]=4
    @test T.endpoint_agreement(joint,claim,c,viewof(wrong)).status==:refuted
    # One colour on the entering frontier changed, a member was lost,
    # displaced or duplicated, or the whole image is clipped.
    for patch in (f->f[5,4]=3,f->f[6,4]=5,f->(f[7,6]=5;f[7,7]=2),f->f[1:4,1].=9)
        a=copy(c.frame)
        patch(a)
        @test all(isnothing,T.endpoint_input(joint,viewof(a),(0,0)))
    end
    @test all(isnothing,T.endpoint_input(joint,sample(2,1),(0,0)))
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(joint))))
    @test T.endpoint_input(restored,c,(3,2))==input
    @test T.semantic_hash(T.support_syntax(restored))==T.semantic_hash(T.support_syntax(joint))
    broken=copy(after.frame)
    broken[2:5,7].=5
    broken[2:5,8].=9
    @test !any(j->first(first(j.parts).selectors).kind=="group_translation",
        T.synthesize_effect_programs(before,viewof(broken)).compositions)
    # Independent residual evidence may cover only the changed subset,
    # never the full object or its identity.
    mem=T.TransitionMemory()
    T.queue_supports!(mem,before,after,(0,1,"1"),0,(0,0),"e2","e1","context")
    T.expand_support_transitions!(mem,8)
    @test any(v->v.rule isa T.JointSupportTransform && T.support_syntax(v.rule)==T.support_syntax(joint) &&
        !v.supported,values(mem.candidates))
end

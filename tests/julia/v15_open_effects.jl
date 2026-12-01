using Test, TddESCat
const OpenEffects = TddESCat

@testset "An open color output reads an executable before-role relation" begin
    function example(color,event)
        frame=zeros(UInt8,12,12)
        frame[3,3:4].=0x01
        frame[5:7,8].=color
        role=OpenEffects.ColorCell[(2,2,0x01),(3,2,0x01)]
        effect=OpenEffects.LocalEffect(:pigment,role,[(x,y,color) for (x,y,_) in role],
            [1,Int(color)],[(2,2),(3,2)],(;))
        return (;before=frame,before_ref="before-"*event,effect,event)
    end
    relation=OpenEffects.compile_open_effect_relation([example(0x04,"one"),example(0x07,"two")])
    @test !isnothing(relation)
    @test relation.certificate.rank>0
    held=example(0x0b,"third")
    groups=OpenEffects.public_components(held.before)
    output=OpenEffects.open_effect_value(relation,held.effect.before,groups)
    @test output.value==0x0b
    model=OpenEffects.EffectModel(:pigment,OpenEffects.shape_template(held.effect.before),(2,2),[1,4],
        OpenEffects.ColorCell[],false,nothing,OpenEffects.CountDomain(),[],nothing,relation)
    fitted=OpenEffects.result_model(model,held.before,groups,[],Dict("id"=>1))
    @test fitted.expected==0x0b
    @test fitted.reads==["before-one","before-two","one","two"]
    @test fitted.expression.kind=="unique_before_role_color"
    ambiguous=copy(held.before)
    ambiguous[8:10,3].=0x06
    @test isnothing(OpenEffects.open_effect_value(relation,held.effect.before,OpenEffects.public_components(ambiguous)))
end

@testset "A compound open effect preserves its shared output role" begin
    color=OpenEffects.ColorCell[(2,2,0x01),(3,2,0x01)]
    read=(;structure=(;joint_links=[(;phase="after",left=1,right=2)]))
    m=(;output_relation=read)
    rule=(;effects=[m,(;output_relation=nothing)])
    paint=(;family=:pigment,basis=color,expected=4)
    @test OpenEffects.open_joint_bindings_agree(rule,[paint,paint])
    @test !OpenEffects.open_joint_bindings_agree(rule,[paint,merge(paint,(;expected=7))])
    translated=(;family=:translation,basis=color,expected=(5,-2))
    @test OpenEffects.open_joint_output(translated)==OpenEffects.ColorCell[(7,0,0x01),(8,0,0x01)]
end

@testset "Exact rank separates nonrectangular legality and unknown cells" begin
    declared=[0 2 2;1 -2 -1;2 5 7]
    rank=OpenEffects.rational_cut(declared)
    @test rank.status==:rectangular
    @test rank.factor.rank==2
    @test rank.factor.left*rank.factor.right==declared
    mask=Bool[1 0;0 1]
    @test OpenEffects.rational_cut([2 nothing;nothing 3];legal=mask).status==:nonrectangular_legal_domain
    @test OpenEffects.rational_cut([2 nothing;nothing 3]).status==:unknown_legal_cell
    extended=OpenEffects.rational_cut([2 nothing;nothing 3];legal=mask,zero_extend=true)
    @test extended.legality.rank==extended.factor.rank==2
end

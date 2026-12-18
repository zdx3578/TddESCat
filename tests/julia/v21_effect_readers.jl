using Test, TddESCat

@testset "独立用途按整行作答，区分全称保证、实际值和保守边界" begin
    T=TddESCat
    images=[(;value,applicable=T.proven) for value in (2,4)]
    quantity(;interval=(3,3))=T.evaluate_dimension(T.COUNT_DIMENSION,images;interval)
    @test quantity().inside===false
    once(xs)=T.evaluate_dimension(T.COUNT_DIMENSION,Iterators.Stateful(xs);interval=[1,2],threshold=3)
    @test isnothing(once(images).inside) && isnothing(once(images).at_least)
    @test once(images[1:1]).inside===true && once(images[2:2]).inside===false
    @test once([]).no_expression && isnothing(once([]).inside)
    @test isnothing(once([first(images),(value=nothing,applicable=T.unknown_truth)]).inside)
    @test_throws ArgumentError quantity(;interval=2)
    @test quantity(;interval=(1,4)).inside===true
    @test isnothing(quantity(;interval=(3,5)).inside)
    @test_throws ArgumentError quantity(;interval=(4,2))
    @test_throws ArgumentError quantity(;interval=(true,2))
    function count(port)
        d=T.COUNT_DIMENSION
        return (;port,family="count",signature=T.dimension_material(d),binding=(;d.unit),
            expected=nothing,complete=true,branches=[(;v.value,applicable="proven") for v in images])
    end
    e=(before_ref="b",reads=["b","origin"],truth="unknown_truth",effects=[count(1),count(2)],
        joint=(complete=true,gap="joint_conflict",rows=[(row=(2,4),),(row=(4,2),)]))
    request(i,k;kw...)=T.effect_requirement(i,k;reason="reserve",kw...)
    answers=(args...)->T.project_effect_readers(e,args)
    q=request(1,:threshold;lower=3)
    p=answers(q,request(2,:threshold;lower=3),request(1,:threshold;lower=2),
        request(1,:threshold;lower=5),request(1,:exact),request(2,:interval;lower=2,upper=4))
    @test p.joint_complete && p.answers[1].failing==[1] && p.answers[2].failing==[2]
    @test T.match_effect_rows(e,Dict(1=>4,2=>4)).verdict==:incompatible
    @test T.match_effect_rows(e,Dict(1=>2,2=>4)).matching==[1]
    @test T.match_effect_rows(e,Dict(1=>4)).verdict==:partial
    @test T.match_effect_rows(e,Dict()).verdict==:unknown
    @test isnothing(p.answers[1].value) && p.answers[1].guarantee===false
    @test p.answers[3].value===p.answers[3].guarantee===true
    @test p.answers[4].value===p.answers[4].guarantee===false
    @test isnothing(p.answers[5].value) && p.answers[6].value===true
    @test isnothing(T.quantity_range_answer(q,2,4))
    @test T.quantity_range_answer(q,3,4)===true
    @test T.quantity_range_answer(q,1,2)===false
    no_link=merge(e,(joint=(complete=false,rows=[],gap="unlinked_successors"),))
    partial=T.project_effect_readers(no_link,[request(1,:threshold;lower=2),q])
    @test !partial.joint_complete && first(partial.answers).value===true
    bad=merge(e,(before_ref=nothing,))
    @test isnothing(only(T.project_effect_readers(bad,(q,)).answers).value)
    @test_throws ArgumentError T.project_effect_readers(merge(e,(effects=[merge(count(1),(binding=(unit="pixels",),)),count(2)],)),(q,))
    @test_throws ArgumentError request(1,:threshold;lower=false)
    @test_throws ArgumentError request(1,:interval;lower=2)
    @test_throws ArgumentError request(1,:maintain;lower=2,window=:indexed,phases=(0,2))
    @test_throws ArgumentError request(1,:exact;window=:indexed,phases=(0,1))
    @test_throws ArgumentError request(1,:maintain;lower=2,window=:final)
    maintain=request(1,:maintain;lower=2)
    @test !answers(maintain).joint_complete
    @test T.read_effect_samples(maintain,[2,3,4]).value===true
    @test isnothing(T.read_effect_samples(maintain,[]).value)
    @test isnothing(T.read_effect_samples(maintain,[2,nothing,4]).value)
    @test T.read_effect_samples(maintain,[2,0,nothing,4])==(value=false,absent=[2],failing=[1])
    q0=request(1,:exact;window=:indexed,phases=(0,))
    q3=request(1,:exact;window=:indexed,phases=(3,))
    @test T.read_effect_samples(q0,[1,2]).value==1
    @test T.read_effect_samples(q3,[1,2]).absent==[3]
    due=request(1,:maintain;lower=2,upper=4,window=:indexed,phases=0:3)
    @test T.read_effect_samples(due,[2,3])==(value=nothing,absent=[2,3],failing=Int[])
    @test T.read_effect_samples(due,[2,5])==(value=false,absent=[2,3],failing=[1])
    @test T.read_effect_samples(request(1,:exact),[1,2]).value==2
end

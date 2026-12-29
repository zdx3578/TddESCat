using Test
using TddESCat
include(joinpath(@__DIR__,"../../julia/TddESCat/src/BranchRevisions.jl"))
const BR=BranchRevisions

@testset "learned argument order and independent revocation" begin
    b=BR.refine([[4,0,3],[4,1,3],[4,0,7]],[6,5,5],[1])
    @test b.fields==[1,2]
    @test BR.refine(b.rows,b.labels,[1,2])===nothing
    @test BR.refine(b.rows,b.labels,[1,1])===nothing
    @test isnothing(BR.refine([[0,1,1],[0,2,3],[0,2,-1]],[1,0,1],[1]))
    q=[4,8,7]
    r=[4,1,9]
    @test BR.learn(b,q,UInt8[],5)==[[2,1]]
    @test BR.learn(b,r,UInt8[],5)==[[1,2]]
    @test isempty(BR.learn(b,q,UInt8[],6))
    @test isempty(BR.learn(b,b.rows[1],UInt8[],6))
    @test_throws ArgumentError BR.compile_reader(b,[2,2])
    @test_throws ArgumentError BR.compile_reader(b,[2,-1])
    @test_throws ArgumentError BR.compile_reader(b,[0,1])
    a=(;terms=[[2,1]],roots=["proof1"],role="a")
    d=(;terms=[[2,1]],roots=["proof2"],role="d")
    @test isnothing(BR.induce(a,a))
    @test isnothing(BR.induce(a,merge(d,(;roots=["proof1"]))))
    @test isnothing(BR.induce(a,merge(d,(;terms=[[1,2]]))))
    rule=BR.induce(a,d)
    @test rule.program==[2,1]
    c=BR.compile_reader(b,rule.program)
    @test BR.predict(c,q).value==5
    @test BR.predict(c,r).value===nothing
    @test BR.predict(c,[9,8,7]).value===nothing
    @test BR.predict(c,q).read==[2]
    @test BR.predict(c,b.rows[2]).read==[2,1]
    d=BR.refine([[0,1],[0,2],[0,2]],[8,3,8],[1],[b"ab",b"ab",b"ac"])
    @test d.fields==[1,-2]
    @test BR.predict(BR.compile_reader(d,[2,1]),[0,9],b"ac").value==8
    y=BR.refine([[1,0,3,8],[1,1,3,7],[1,0,4,7]],[6,5,5],[1])
    f=([1,1,4,8],UInt8[],6)
    fixed=BR.correct(y,[f])
    @test length(fixed.program)==3
    @test BR.predict(BR.compile_reader(BR.bind_shape(y,fixed.shape),fixed.program),first(f)).value==6
    @test isnothing(BR.correct(y,[f,(f[1],f[2],5)]))
    @test isnothing(BR.bind_shape(b,fixed.shape))
    z=[4,1,7]
    @test BR.transport(b,z,UInt8[],1)==6
    @test BR.transport(b,z,UInt8[],2)==6
    @test BR.transport(b,q,UInt8[],2)===nothing
    adapted=BR.correct(b,[(z,UInt8[],6)];parent=rule.program)
    @test adapted.transport==1
    @test BR.forecast(c,b,adapted,z,UInt8[]).value==6
    @test BR.forecast(c,b,adapted,q,UInt8[]).value==5
    @test all(BR.forecast(c,b,adapted,r,UInt8[]).value==v for (r,v) in zip(b.rows,b.labels))
    ambiguous=BR.refine([[0,1,1],[0,2,1],[0,1,2]],[1,2,3],[1])
    @test BR.transport(ambiguous,[0,2,2],UInt8[],1)===nothing
    collisions=BR.refine([[0,1,1],[0,2,1],[0,1,2],[0,2,2],[0,1,3]],[1,2,4,2,1],[1])
    @test BR.transport(collisions,[0,2,3],UInt8[],1)===nothing
end

TddESCat.NativeActionCategory.with_backend(TddESCat.NativeActionCategory.contract()) do
    @testset "withdrawals propagate to conditional calls" begin
        book=TddESCat.KnowledgeAdmissions()
        r=(;program=[2,1],shape=Int[])
        b=BR.refine([[4,0,3],[4,1,3],[4,0,7]],[6,5,5],[1])
        issuer=BR.issue!(book,r,["proof1","proof2"],10)
        c=BR.generation!(book,issuer,b,"recipient",["event1","event2","event3"],12)
        @test c.status==:read
        @test BR.generation!(book,issuer,b,"denied",["proof1"],12).status!=:read
        @test BR.generation!(book,issuer,b,"denied",["event3"],9).status!=:read
        TddESCat.invalidate_dependents!(book.index,["proof1"])
        @test c.receipt.id in book.index.invalid
        @test BR.generation!(book,issuer,b,"late",["e"],14).status!=:read
        renewed=BR.issue!(book,r,["proof3","proof2"],17)
        @test renewed.article.id!=issuer.article.id
        @test BR.generation!(book,renewed,b,"rebuilt",["event1","event2","event3"],19).status==:read
        @test c.receipt.id in book.index.invalid
    end
end

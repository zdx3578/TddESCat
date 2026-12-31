using Test
include(joinpath(@__DIR__,"..","bench","v22_inverse_reads.jl"))

let M=InverseReads
    pic(x...)=M.snapshot([collect(x)])
    @testset "inverse terminal reads | refit after new evidence" begin
        a,b,c=pic(1,0,0,0),pic(0,1,0,0),pic(0,0,1,0)
        rs=[M.Receipt("first",a,b)]
        asks=[[2,1],[4,1],[3,1]]
        first=M.freeze(rs,c,asks)
        @test only(first.proofs).offsets==[(-1,0)]
        @test [t.reason for t in first.answers]==["restore","agrees"]
        @test !first.authority && !first.answers[1].rechecked
        push!(rs,M.Receipt("next",b,c))
        again=M.freeze(rs,c,asks)
        @test again.answers[1].rechecked
        @test only(again.proofs).rechecked=="next"
        @test M.decide(only(again.proofs),c,1)=="outside"
        push!(rs,M.Receipt("stop",a,a))
        @test M.freeze(rs,c,asks).answers[1].reason=="inconsistent"
        @test M.freeze(rs[1:2],c,asks)==again
        @test M.freeze(rs[1:1],c,asks)==first
        @test M.freeze(reverse(rs),c,asks).answers[1].reason=="inconsistent"
        @test M.freeze(M.Receipt[],c,asks).answers[1].reason=="no_split"
        @test_throws ErrorException M.freeze(rs,c,[[0,1]])
        @test_throws ErrorException M.freeze(rs,c,[[1,1],[1,0]])
        @test_throws ErrorException M.freeze(rs,c,[[1,256]])
        @test_throws ErrorException M.freeze(rs,c,[(true,1)])
        @test_throws ErrorException M.freeze(rs,c,[[2,1,3]])
        @test_throws ErrorException M.snapshot([[0],[0,1]])
        @test_throws ErrorException M.snapshot([[true]])
    end
    @testset "inverse terminal reads | ambiguous or nonbinary branch" begin
        a,b=pic(1,0,1,2,0,2),pic(1,1,1,2,0,2)
        q=pic(1,0,0,0,0,0)
        rs=[M.Receipt("left",a,b)]
        first=M.freeze(rs,q,[[2,1],[4,1]])
        @test only(first.proofs).offsets==[(-1,0),(1,0)]
        @test [t.reason for t in first.answers]==["ambiguous","restore"]
        push!(rs,M.Receipt("third",a,pic(1,1,1,2,2,2)))
        @test only(M.freeze(rs,a,[[5,1]]).answers).reason=="other_values"
        @test M.fit(rs,(1,6),0,1).third==("third",5,2)
        pre=M.Receipt("only",pic(1,0,1,2,2,2),pic(1,1,1,2,2,2))
        @test isnothing(M.fit([pre,rs[1]],(1,6),0,1).rechecked)
        @test M.fit([pre,rs[1],M.Receipt("again",a,b)],(1,6),0,1).rechecked=="again"
    end
    @testset "inverse terminal reads | signed offsets on a full square" begin
        for i in 0:15, j in 0:15
            cells(n)=[[(n>>(x+2*y))&1 for x in 0:1] for y in 0:1]
            a,b=cells(i),cells(j)
            p=M.fit([M.Receipt("one",M.snapshot(a),M.snapshot(b))],(2,2),0,1)
            positive=any(a[y][x]==0 && b[y][x]==1 for x in 1:2,y in 1:2)
            matches(dx,dy)=all(a[y][x]!=0 || ((b[y][x]==1)==
                (1<=x+dx<=2 && 1<=y+dy<=2 && a[y+dy][x+dx]==1)) for x in 1:2,y in 1:2)
            expected=positive ? [(dx,dy) for dy in -1:1 for dx in -1:1 if matches(dx,dy)] : nothing
            @test p.offsets==expected
        end
    end
    @testset "inverse terminal reads | temporal boundary" begin
        start="""{"op":"start","frame":[[1,0,0,0]]}"""
        issue="""{"op":"issue","command":[1,-1,-1],"targets":[[2,1]]}"""
        close="""{"op":"close","frame":[[0,1,0,0]],"event":"a","continuous":false}"""
        final=replace(close,"\"a\""=>"\"b\"")
        stream(lines...)=IOBuffer(join(lines,"\n"))
        buf=IOBuffer()
        @test M.solve(stream(start,issue,close,issue,final),buf)==2
        answer=M.JSON.parse(last(split(String(take!(buf)),"\n",keepempty=false)))
        @test isempty(answer["verdict"]["proofs"])
        for bad in ((issue,), (start,close), (start,issue), (start,issue,start),
                    (start,issue,issue), (start,issue,close,issue,close),
                    (start,replace(issue,"[1,-1,-1]"=>"[7,-1,-1]"),close),
                    (start,replace(issue,"[1,-1,-1]"=>"[1.0,-1,-1]"),close),
                    (start,replace(issue,"[1,-1,-1]"=>"[6,-1,0]"),close))
            @test_throws ErrorException M.solve(stream(bad...),IOBuffer())
        end
    end
end

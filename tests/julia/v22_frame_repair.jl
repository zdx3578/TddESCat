using Test
include(joinpath(@__DIR__,"../bench/v22_frame_repair.jl"))

with_test_kernel(ARGS[1]) do worker
    learning=E.QuotientLearning(worker)
    @testset "不同读数共享一个真商，未见值与相互否定分别保留" begin
        frames=[UInt8[x x] for x in 0:3]
        model=learn(learning,frames,[1,1,2,2])
        @test model.roots==2 && length(model.blocks)==1
        @test all(length(a.steps)>0 for b in model.blocks for g in b.reads for a in g)
        for (f,expected) in zip(frames,[1,1,2,2])
            ans=agreement(model,f)
            @test ans.opinion==expected && ans.votes==Dict(string(expected)=>"2")
            @test ans.unbound=="0" && !ans.conflict
        end
        unbound=agreement(model,UInt8[3 5])
        @test isnothing(unbound.opinion) && unbound.unbound=="1" && !unbound.conflict
        crossed=agreement(model,UInt8[3 0])
        @test isnothing(crossed.opinion) && crossed.conflict && crossed.unbound=="0"
        impossible=learn(learning,[frames[1],frames[1],frames[2]],[1,2,2])
        @test impossible.conflict==(1,2) && isempty(impossible.blocks)
        @test isnothing(agreement(impossible,frames[2]).opinion)
    end
    @testset "多个并列读数组合的共同答案与逐项求值相同" begin
        frames=[UInt8[x x y y z] for x in 0:1 for y in 0:1 for z in 0:1]
        model=learn(learning,frames,[1+Int(f[1]!=f[3]) for f in frames])
        @test model.roots==4
        for a in 0:2, b in 0:2, c in 0:2, d in 0:2
            row=UInt8[a b c d 0]
            raw=[x>1||y>1 ? nothing : 1+Int(x!=y) for x in (a,b) for y in (c,d)]
            answers=Set(x for x in raw if !isnothing(x))
            answer=length(answers)==1 && !any(isnothing,raw) ? only(answers) : nothing
            calc=agreement(model,row)
            @test calc.unbound==string(count(isnothing,raw))
            @test calc.opinion===answer
            @test calc.conflict==(length(answers)>1)
            @test calc.votes==Dict(string(v)=>string(count(==(v),raw)) for v in answers)
        end
    end
end

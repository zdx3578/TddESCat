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
    @testset "已发布的像读数只随完整目标对应迁移" begin
        frames=[UInt8[9 9 9; x x 9; 9 9 9] for x in 0:3]
        model=learn(learning,frames,[1,1,2,2])
        fresh=UInt8[9 9 9; 0 0 9; 9 2 3]
        @test agreement(model,fresh).opinion==1
        @test agreement(model,fresh;shift=(1,1)).opinion==2
        unknown=agreement(model,fresh;shift=(2,1))
        @test unknown.opinion===nothing && unknown.unbound=="1"
        f=UInt8[3 4 4; 1 3 4; 1 1 3]
        function entry(dx,dy;label="left",right="right")
            part(name,x,y,old)=Dict("definition"=>name,"phase"=>Dict("kind"=>"indexed","index"=>0),
                "old"=>old,"value"=>7,"cells"=>[[x+dx,y+dy,1]])
            Dict("programs"=>[part(label,0,0,3),part(right,1,0,4)])
        end
        ref=repair_shape(entry(0,0),f)
        moved=entry(1,1;label="new",right="other")
        reverse!(moved["programs"])
        alt=repair_shape(moved,f)
        @test ref.geometry==alt.geometry && ref.owners!=alt.owners
        @test alt.anchor .- ref.anchor==(1,1)
        moved["programs"][1]["value"]=8
        @test repair_shape(moved,f).geometry!=ref.geometry
        @test_throws ArgumentError repair_shape(entry(0,0;label="same",right="same"),f)
        @test_throws ArgumentError repair_shape(entry(1,0),f)
        @test_throws ArgumentError repair_shape(entry(2,2),f)
        overlapping=entry(0,0)
        push!(overlapping["programs"][1]["cells"],[0,0,1])
        @test_throws ArgumentError repair_shape(overlapping,f)
    end
    @testset "新前缀不得改写原假说或复用同次实收" begin
        function row(n,pixels,y,x)
            target=Dict("definition"=>string(x),"phase"=>Dict("kind"=>"indexed","index"=>0),
                        "cells"=>[[x,0,1]],"old"=>9,"value"=>4)
            Dict("programs"=>[target],"step"=>n,"frame"=>[pixels],"before"=>string(n),
                "probe"=>[2,-1,-1],"arms"=>Dict("probe"=>"a","issued"=>"b"),"complete"=>Dict("probe"=>y))
        end
        source=Dict("game"=>"example","seal"=>"one",
            "rows"=>[row(1,[9,1,1,2],true,0),row(2,[9,0,0,2],false,0),
                     row(3,[9,1,1,3],true,0),row(4,[9,0,0,3],false,0)])
        target=Dict("game"=>"example","seal"=>"two",
            "rows"=>[row(1,[8,9,1,1],true,1),row(2,[8,9,1,1],true,1),
                     row(3,[8,9,0,1],false,1),row(4,[8,9,0,0],true,1)])
        firstpass=transfer_repair(worker,source,target)
        @test (firstpass.roots,firstpass.fresh)==(2,3)
        @test firstpass.summary["moved"]==(;right=1,unknown=1,wrong=1)
        @test firstpass.observations[3].moved.conflict
        target["rows"][4]["complete"]["probe"]=false
        updated=transfer_repair(worker,source,target)
        @test all(a.moved==b.moved && a.raw==b.raw for (a,b) in zip(firstpass.observations,updated.observations))
        @test updated.summary["moved"]==(;right=2,unknown=1,wrong=0)
        for k in (2,3)
            bad=deepcopy(target)
            bad["rows"][1]["step"]=k
            @test_throws ArgumentError transfer_repair(worker,source,bad)
        end
        @test_throws ArgumentError transfer_repair(worker,source,source)
        target["rows"][3]["programs"][1]["phase"]["index"]=1
        @test_throws ArgumentError transfer_repair(worker,source,target)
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

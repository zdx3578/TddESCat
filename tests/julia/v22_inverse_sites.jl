using Test, JSON
include(joinpath(@__DIR__,"..","bench","v22_inverse_sites.jl"))

@testset "固定集合的唯一最小扩张和查询位置的支持" begin
    S=InverseSites
    subsets=[BitSet(k for k in 1:4 if isodd(m>>(k-1))) for m in 0:15]
    for yes in subsets,no in subsets
        b=S.basis(yes,no)
        for n in 1:4
            r=S.challenge(b,n)
            ok=[s for s in subsets if n in s && issubset(yes,s) && isdisjoint(no,s)]
            @test r.possible==!isempty(ok)
            @test r.singleton==any(s->length(s)==1,ok)
            if r.possible
                @test isnothing(r.conflict)
                @test only(filter(s->length(s)==r.minimum,ok))==union(yes,[n])
            else
                @test isnothing(r.minimum)
                @test r.conflict==minimum(intersect(no,union(yes,[n])))
            end
        end
    end
end

@testset "行动之前冻结，同令同坐标取证，边界清空" begin
    S=InverseSites
    start=(;op="start",frame=[[1,0,1,2,0]])
    issue=(;op="issue",command=[6,1,3],targets=[])
    other=merge(issue,(;command=[6,1,2]))
    query=merge(issue,(;targets=[[2,1],[3,1]]))
    close(id,f;live=true)=(;op="close",event=string(id),continuous=live,frame=f)
    teach(i)=close(i,[[1,1,1,2,0]])
    back(i)=close(i,start.frame)
    lastframe=[[0,0,0,0,0]]
    history=Any[start,issue,teach(1),other,back(2),issue,teach(3),other,close(4,lastframe)]
    function run(items)
        input=IOBuffer(join(JSON.json.(items),"\n")*"\n")
        sink=IOBuffer()
        n=S.solve(input,sink)
        seekstart(sink)
        r=JSON.parse.(readlines(sink))
        @test n==length(r)
        last(r)
    end
    result=run([history;Any[query,back(5)]])
    @test result==run([history;Any[query,close(5,lastframe;live=false)]])
    @test result["teachers"]==["1","3"]
    @test length(result["bases"])==1
    @test [c["minimum"] for c in result["proposals"]]==[1,2]
    @test isempty(run([history;Any[merge(query,(;command=[6,3,1])),back(5)]])["proposals"])
    cut=copy(history)
    cut[end]=close(4,lastframe;live=false)
    @test isempty(run([cut;Any[query,back(5)]])["proposals"])
    @test_throws ErrorException run([history;Any[query]])
    @test_throws ErrorException run([history;Any[query,query]])
    @test_throws ErrorException run([history;Any[query,back(4)]])
    @test_throws ErrorException run([history;Any[merge(query,(;command=[7,-1,-1])),back(5)]])
end

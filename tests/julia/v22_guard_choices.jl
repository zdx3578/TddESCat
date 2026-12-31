module GuardChoiceTests
using Test, TddESCat
const M=TddESCat.MotionRevisions

function probe(j,answers;aliases=[[i] for i in eachindex(answers)], slots=[1,2], omitted=Int[],
               keys=[[i] for i in eachindex(answers)], width=maximum(Iterators.flatten(aliases)))
    alternatives=[(;key,answer) for (key,answer) in zip(keys,answers)]
    status=1 in answers && 2 in answers ? "disagreement" :
        nothing in answers ? "outside_image" : "defined"
    guard=(;basis=(1,2),ops=string.(1:width),depth=1,slots,omitted,aliases,alternatives,status)
    (;command=(6,j,5),outside=Int[],guard,guaranteed=Int(status=="disagreement"),purpose="moves")
end

@testset "同一读数在不同查询上的别名分裂，保留未知与完整命令" begin
    a=probe(1,[2,1,nothing];aliases=[[1,2],[3],[4]])
    b=probe(2,[2,1,1,nothing])
    s=M.guard_choices([a,b])
    @test s.menu==[(6,1,5),(6,2,5)]
    @test [x.masks for x in s.classes]==[[1],[2],[4],[8]]
    @test [x.answers for x in s.classes]==[[2,2],[2,1],[1,1],[nothing,nothing]]
    @test s.before==(3,2)
    @test s.preferred==s.menu
    @test all(o->4 in o.survivors,Iterators.flatten(r.outcomes for r in s.ranking))
    @test isnothing(M.guard_choices([a]))
    @test isnothing(M.guard_choices([a,merge(b,(;outside=[1]))]))
    @test isnothing(M.guard_choices([a,merge(b,(;purpose="displacement"))]))
    @test isnothing(M.guard_choices([a,probe(2,[1,2,2,nothing];slots=[1,3])]))
    @test isnothing(M.guard_choices([a,probe(2,[1,2,nothing];width=4)]))
    @test isnothing(M.guard_choices([a,probe(2,[1,2,nothing];width=4,omitted=[4])]))
    @test isnothing(M.guard_choices([a,probe(2,[1,2,nothing];width=12)]))
    @test_throws ArgumentError M.guard_choices([a,a])
    @test_throws ArgumentError M.guard_choices([a,probe(2,[1,2];aliases=[[1,2],[2,4]])])
    @test_throws ArgumentError M.guard_choices([a,probe(2,[1,2];keys=[[1],[1]],width=4)])
    @test_throws ArgumentError M.guard_choices([a,probe(2,Any[1,2,true];width=4)])
    both=probe(3,[1,2];aliases=[[1,2],[3,4],[5]],keys=[[1,2],[3]])
    same=probe(4,[1,1,1,1,2];keys=[[1,3],[1,4],[2,3],[2,4],[5]])
    r=M.guard_choices([both,same])
    @test [x.masks for x in r.classes]==[[5,6,9,10],[16]]
    @test r.before==(1,2)
    @test all(x->x.worst==(0,0),r.ranking)
    @test M.guard_indices(M.guard_column(probe(1,[1,2];aliases=[[1],[11]]).guard).domain)==[1,1024]
end

function brute(rows)
    conflict(x,y)=any(!isnothing(a) && !isnothing(b) && a!=b for (a,b) in zip(x,y))
    pairs=count(conflict(rows[i],rows[j]) for i in eachindex(rows) for j in 1:i-1)
    (pairs,count(col->1 in col && 2 in col,zip(rows...)))
end

@testset "穷举三列三行二值与未知，按活跃行为逐对核分" begin
    cols=vec(collect(Iterators.product(ntuple(_->(1,2,nothing),3)...)))
    split=[a for a in cols if 1 in a && 2 in a]
    checks=0
    for a in split, b in split, c in cols
        calls=[probe(i,collect(x)) for (i,x) in pairs((a,b,c))]
        rows=unique(collect(zip(a,b,c)))
        s=M.guard_choices(calls)
        @test s.before==brute(rows)
        for (j,r) in pairs(s.ranking)
            costs=map(1:2) do v
                live=filter(x->x[j] in (v,nothing),rows)
                @test r.outcomes[v].cost==brute(live)
                brute(live)
            end
            @test r.worst==maximum(costs)
        end
        checks+=1
    end
    @test checks==3888
end

end

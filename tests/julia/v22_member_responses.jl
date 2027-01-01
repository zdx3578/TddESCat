module MemberResponseTests
using Test, TddESCat
const R=TddESCat.MotionRevisions.MemberResponses
const cmd=(1,-1,-1)
sample(n,u,v,c=cmd)=R.Sample(string(n),c,permutedims(UInt8.(u)),permutedims(UInt8.(v)))

@testset "响应对覆盖与可选端点" begin
    # All sets of observed pairs and half pairs on a binary alphabet.
    pairs=[(x,y) for x in -1:1 for y in -1:1 if (x,y)!=(-1,-1)]
    graph=[(x,y) for x in 0:1 for y in 0:1]
    for mask in 0:255
        observed=[p for (j,p) in enumerate(pairs) if !iszero(mask & (1<<(j-1)))]
        c=R.cover(observed)
        best=Vector{R.Point}[]
        for z in 0:15
            edges=[p for (j,p) in enumerate(graph) if !iszero(z & (1<<(j-1)))]
            all(t->any(e->all(q->t[q] in (-1,e[q]),1:2),edges),observed) || continue
            !isempty(best) && length(edges)<length(first(best)) && empty!(best)
            (isempty(best) || length(first(best))==length(edges)) && push!(best,edges)
        end
        @test length(first(best))==R.minimum_classes(c)
        for t in observed, i in 1:2
            t[i]==-1 || continue
            opts=Set(e[i] for edges in best for e in edges if e[3-i]==t[3-i])
            @test R.partner(c,3-i,t[3-i])==(length(opts)==1 ? only(opts) : -1)
        end
    end
    @test_throws ArgumentError R.cover([(-2,0)])
    @test_throws ArgumentError R.partner(R.cover([(3,4)]),3,4)
end

@testset "反例只撤回受影响的解释" begin
    r=sample(1,[1,2,1],[2,2,1])
    s=sample(2,[1,1,1],[1,1,1])
    z=sample(3,[1,2,1],[1,2,1])
    rel=R.revise([r,s],1,2)
    @test rel.mode==:relative
    @test R.forecast(rel,cmd,s.after)==[(1,2,1,1,1,1),(2,-1,1,1,1,1),(3,1,-1,-1,-1,-1)]
    @test_throws ArgumentError R.forecast(rel,cmd,s.after;invalid=["2"])
    @test_throws ArgumentError R.forecast(rel,(2,-1,-1),s.after)
    @test_throws ArgumentError R.forecast(rel,cmd,zeros(UInt8,2,3))
    @test R.revise([r,sample(4,[1,1,1],[2,1,1])],1,2).mode==:fixed
    @test R.revise([r,sample(4,[1,2,1],[2,2,1])],1,2).mode==:both
    swap=R.revise([sample(1,[1,2,1,1],[2,2,1,1]),sample(2,[1,2,1,2],[1,2,1,2])],1,2)
    @test swap.mode==:read
    @test only(swap.rules).delta==(3,0)
    @test R.forecast(swap,cmd,ones(UInt8,1,4))[1]==(1,2,1,-1,2,2)
    @test R.revise([r,z],1,2).mode==:unresolved
    @test R.revise([r,z],1,2).witness==(1,2,1)
    @test_throws ArgumentError R.revise([r,r],1,2)
    @test_throws ArgumentError R.revise([r],1,2)
    @test_throws ArgumentError R.revise([r,sample(5,[1,1,1],[1,1,1],(2,-1,-1))],1,2)
    @test_throws ArgumentError sample(1,[1],[1],(6,-1,-1))
    @test_throws ArgumentError sample(1,[1],[1,2])
    rows=[sample(1,[1,2,1,3],[2,2,1,3]),sample(2,[1,2,1,1],[2,2,1,7])]
    m=R.revise(rows,1,2)
    @test m.mode==:response
    @test R.minimum_classes(only(m.rules).classes)==2
    @test last(R.forecast(m,cmd,rows[2].before))[end]==-1
end

@testset "从终色冲突恢复仍正确的用途并发现新过程" begin
    start=[1,2,1,1,1,1,1,1]
    hit=[2,2,1,1,1,1,1,1]
    series=R.Sample[]
    frame=start
    for (n,x) in enumerate((0,3,4,5,0,6))
        input=n in (1,6) ? cmd : (3,-1,-1)
        output=copy(input==cmd ? hit : frame)
        n==5 && (output=copy(start))
        x>0 && (output[x]=3)
        push!(series,sample(n,frame,output,input))
        frame=output
    end
    rows=series[[1,6]]
    model=R.revise(rows,1,2)
    @test model.mode==:unresolved
    result=R.composed(model,rows,series)
    @test result.plan.writes==[7]
    @test result.plan.routes==[(3,1,1,0)]
    @test only(filter(r->first(r)==7,result.predictions))[end]==3
    @test_throws ArgumentError R.composed(model,rows,series;invalid=["5"])
    @test_throws ArgumentError R.composed(model,rows,series[[1,2,4,5,6]])
end

@testset "联动路径与损失的顺序证据" begin
    layers=[Set([(i,1),(5-i,3)]) for i in 1:3]
    @test R.paths(layers)==[(1,1,1,0),(4,3,-1,0)]
    @test isnothing(R.paths(layers[1:2]))
    @test isnothing(R.paths([layers[1],Set([(3,3)]),layers[3]]))
    @test isnothing(R.paths([layers[1],layers[1],layers[1]]))
    @test isnothing(R.paths([Set([(i,1),(i,2)]) for i in (1,2,4)]))
end
end

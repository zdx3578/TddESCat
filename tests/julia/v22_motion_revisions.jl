module MotionRevisionTests
using Test, TddESCat
const T=TddESCat
const M=T.MotionRevisions
const N=T.NativeActionCategory

@testset "按未断路径约束撤边，保留正连接和独立性" begin
    edges=[(1,2,1),(2,4,2),(1,3,3),(3,4,4)]
    split=M.repair_links(4,edges,[(1,4)],[(1,2)])
    @test split.status=="complete"
    @test split.first_path.path==[1,2]
    @test Set(split.solutions)==Set([[2,3],[2,4]])
    @test M.repair_links(4,edges,[(1,4)],[];limit=1).status=="limited"
    @test M.repair_links(4,edges,[(1,4)],[(1,2),(2,4)]).status=="incompatible"
    @test M.repair_links(4,[(1,2,0),(2,4,1),(1,3,0),(3,4,1)],[(1,4)],[]).solutions==[[1]]
    @test M.repair_joins(4,edges,[(1,4)],[(1,3)]).solutions==[[1,2]]
    @test M.repair_joins(4,edges,[(1,4)],[];limit=1).status=="limited"
    @test M.repair_joins(4,edges,[(1,4)],[(1,4)]).status=="incompatible"
    @test_throws ArgumentError M.repair_links(3,edges,[],[])
    @test_throws ArgumentError M.repair_joins(3,edges,[],[])

    # Independent oracle over every subset of a small cyclic graph,
    # including shared conditions, protected pairs and parallel edges.
    for labels in Iterators.product(ntuple(_->0:2,4)...)
        e=[(u,v,g) for ((u,v,_),g) in zip(edges,labels)]
        for add in (true,false)
            valid=Vector{Int}[]
            for mask in 0:3
                key=[i for i in 1:2 if !iszero(mask & (1<<(i-1)))]
                closure=Matrix{Bool}([i==j for i in 1:4,j in 1:4])
                for (u,v,g) in e
                    (g==0 || (g in key)==add) && (closure[u,v]=closure[v,u]=true)
                end
                for k in 1:4,i in 1:4,j in 1:4
                    closure[i,j] |= closure[i,k] && closure[k,j]
                end
                closure[1,4]==add && closure[1,2]!=add &&
                    !any(s->issubset(s,key),valid) && push!(valid,key)
            end
            f=add ? M.repair_joins : M.repair_links
            @test Set(f(4,e,[(1,4)],[(1,2)]).solutions)==Set(valid)
        end
    end
end

@testset "差分投影、越界和时相恢复" begin
    a=UInt8[0 2 3 0 0;0 2 3 0 0]
    b=UInt8[0 0 0 2 3;0 0 0 2 3]
    seeds=M.discover(a,b)
    @test length(seeds)==3
    u=only(filter(t->t.kind=="union",seeds))
    s=M.bind(u,a,M.layers(a))
    t=M.bind(u,b,M.layers(b))
    @test t.origin.-s.origin==(2,0)
    @test t.paint==s.paint
    overlap=M.transfer(a,s,(1,0))
    @test overlap.entering==[2,4] && overlap.leaving==[1,3]
    out=M.transfer(a,s,(-2,0))
    @test out.outside==[1,3] && out.entering==[2,4]
    damaged=copy(b)
    damaged[2,end]=0
    @test isnothing(M.bind(u,damaged,M.layers(damaged)))
    @test_throws ArgumentError M.transfer(damaged,t,(0,1))
    initial=UInt8[2 0 2;0 2 0;2 0 2]
    middle=fill(UInt8(2),3,3)
    rows=M.bridges(initial,[middle,initial])
    @test length(rows)==1 && only(rows).arity==4
    @test only(rows).fresh==[2,4,6,8]
    @test length(only(rows).groups)==5
    @test isempty(M.bridges(initial,[initial]))
    @test isempty(M.bridges(initial,[middle,middle]))
    @test only(M.bridges(initial,[zeros(UInt8,3,3),initial])).color==0
    @test isempty(M.bridges(initial,[fill(UInt8(7),3,3),initial]))
end

function joint()
    events=["p","q","r","s"]
    x=[2,2,9,9]
    y=[1,4,1,4]
    actual=[1,2,2,1]
    proof=M.project([x,y,x],actual,[2,4,2],events)
    constant=M.project([x,y],fill(2,length(x)),[33,42],events)
    @test constant.answer==2 && only(constant.alternatives).key==Int[]
    @test proof.status=="defined" && proof.answer==2 && proof.aliases==[[1,3],[2]]
    @test only(proof.alternatives).key==[1,2]
    @test only(proof.alternatives).support==[2]
    @test all(!isnothing,only(proof.alternatives).deletions)
    @test M.project([x,y],actual,[2,4],events;limit=1).status=="limited"
    @test M.project([x,y],actual,[0,4],events).status=="outside_image"
    @test M.project([x,x],x,[2,9],events).status=="disagreement"
    @test M.project([x],actual,[2],events).status=="inseparable"
    @test M.project([x,y],actual,[2,nothing],events).status=="missing_read"
    @test_throws ArgumentError M.project([x],actual,[2],["p","p","q","r"])
end
@testset "原生商上因子、竞争解与删项反例" begin
    joint()
    N.with_backend(joint,N.contract())
end
end

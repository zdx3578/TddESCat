module FinitePresentationTests
using TddESCat, Test
const F=TddESCat.FinitePresentations
const N=TddESCat.NativeActionCategory

@testset "有向重边、按需路径与方程，删签名后保留原始用途反例" begin
    g=F.graph(3,[(1,2),(1,2),(2,3),(3,1)])
    a=F.arrow(2,2,[2,1])
    b=F.arrow(2,2,[1,1])
    model=F.interpretation(g,[2,2,2],[a,a,b,a];equations=[(1,[1],[2])])
    route=F.path(g,1,[1,3])
    @test F.path(g,1,[1,3,4])==F.concat(route,F.path(g,3,[4]))
    @test F.concat(F.path(g,1,Int[]),route)==route
    @test F.evaluate(model,route).values==[1,1]
    @test F.evaluate(model,F.path(g,1,Int[])).values==[1,2]
    @test_throws ArgumentError F.path(g,1,[3,1])
    repeated=[(1,1,2),(2,2,1),(4,1,2)]
    @test F.observed_path([repeated,repeated]).occurrences==6
    @test_throws ArgumentError F.observed_path([repeated,[(1,1,2),(2,2,1),(4,2,1)]])
    @test_throws ArgumentError F.observed_path([repeated,reverse(repeated)])
    @test_throws ArgumentError F.interpretation(g,[2,2,2],[a,b,b,a];equations=[(1,[1],[2])])
    @test_throws ArgumentError F.graph_map(g,g,[1,2,3],[1,1,3,4];monic=true)
    @test_throws ArgumentError F.graph_map(g,g,[1,3,2],[1,2,3,4])
    embedding=F.graph_map(F.graph(2,[(1,2)]),g,[1,2],[1])
    tr=F.transformation(model,model,[F.unit(2),F.unit(2),F.unit(2)])
    forgotten=F.forget(tr,tr,embedding,[1,1,2],[3,4,3])
    @test forgotten.erased.vertices==[3] && forgotten.erased.edges==[2,3,4]
    @test length(forgotten.erased.equations)==1
    @test forgotten.recovery.failure==(1,2)
    @test F.square(a,b,F.unit(2),b)
    @test_throws ArgumentError F.square(a,b,F.unit(2),F.unit(2))
    @test_throws ArgumentError F.transformation(model,model,[a,a,a])
    # Local equalities on all earlier generators are insufficient.
    last=F.interpretation(g,[2,2,2],[a,a,b,b])
    @test_throws ArgumentError F.transformation(model,last,[F.unit(2) for _ in 1:3])
end

function example()
    # The complete category [1], with named source, target and arrow.
    g=F.graph(2,[(1,1),(2,2),(1,2)])
    table=Dict((1,1)=>1,(1,3)=>3,(3,2)=>3,(2,2)=>2)
    C=F.internal(g,[1,2],table)
    C,table
end

@testset "内部范畴、预层、可表性、元素投影与内部函子" begin
    C,table=example()
    f=F.interpretation(C.graph,[1,1],[F.unit(1) for _ in 1:3];opposite=true)
    @test F.representable(C,f,2,1).bindings==[[3],[2]]
    @test_throws ArgumentError F.representable(C,f,1,1)
    inflated=F.interpretation(C.graph,[2,1],[F.unit(2),F.unit(1),F.arrow(1,2,[1])];opposite=true)
    @test_throws ArgumentError F.representable(C,inflated,2,1)
    @test_throws ArgumentError F.interpretation(C.graph,[1,2],
        [F.unit(1),F.unit(2),F.arrow(1,2,[1])];opposite=true)
    lifted=F.elements(C,inflated)
    @test lifted.objects==[(1,1),(1,2),(2,1)]
    @test lifted.projection.vertices==[1,1,2]
    @test lifted.projection.edges==[1,1,2,3]
    @test_throws ArgumentError F.internal_functor(lifted.category,C,[2,1,2],[1,1,2,3])
    @test_throws ArgumentError F.internal(C.graph,[1,2],filter(pair->first(pair)!=(1,3),table))
    @test_throws ArgumentError F.internal(C.graph,[1,2],merge(table,Dict((3,1)=>3)))
    @test_throws ArgumentError F.internal(C.graph,[2,1],table)
    m=F.graph(1,[(1,1),(1,1),(1,1)])
    mult=Dict((i,j)=>(i==1 ? j : j==1 ? i : i==j ? 1 : 2) for i in 1:3 for j in 1:3)
    @test_throws ArgumentError F.internal(m,[1],mult)
end

@testset "作用、缺测及先后文稳定性，最短已证区分后缀" begin
    complete=F.action_category([1 2;2 1],1,[1 2;2 1])
    @test complete.status=="total" && length(complete.category.graph.src)==4
    @test F.action_category([1 2;2 1],1,[1 2;2 0]).status=="partial"
    @test_throws ArgumentError F.action_category([1 2;2 1],1,[1 2;2 2])
    @test_throws ArgumentError F.action_category([1 2;2 1],1,[2 1;2 1])
    @test_throws ArgumentError F.internal_functor(complete.category,complete.category,[1,2],[2,1,3,4])
    loop=F.graph(1,[(1,1),(1,1),(1,1)])
    cyclic=F.internal(loop,[1],Dict((i,j)=>mod1(i+j-1,3) for i in 1:3 for j in 1:3))
    @test_throws ArgumentError F.internal_functor(cyclic,cyclic,[1],[1,2,2])
    rejected=F.quotient(cyclic,[(1,2)],[[7,7,9]])
    @test rejected.status=="conflict" && 3 in rejected.witness
    quotient=F.quotient(cyclic,[(1,2)],[[7,7,7]])
    @test quotient.status=="factor" && quotient.functor.edges==[1,1,1]
    @test quotient.induced==[[7]]
    observed=[3 0;4 0;5 5;5 6;5 5;6 6]
    suffix=F.distinguish(observed,[1,1,1,1,1,2],1,2)
    @test suffix.status=="different" && suffix.word==[1,2]
    @test F.distinguish(zeros(Int,2,2),[1,1],1,2).status=="unmeasured"
    @test F.distinguish([2 1;1 2],[1,1],1,2).status=="stable"
end

@testset "切片、换基、可追溯的多后继及安全的非空约束" begin
    left=F.arrow(3,2,[1,2,1])
    right=F.arrow(2,2,[1,2])
    @test F.over(left,right,left)
    @test_throws ArgumentError F.over(left,right,F.arrow(3,2,[2,1,1]))
    base=F.base_change(left,F.arrow(3,2,[1,1,2]))
    @test base.pairs==[(1,1),(1,2),(2,3),(3,1),(3,2)]
    h=F.lift(base,F.arrow(2,3,[1,3]),F.arrow(2,3,[2,1]))
    @test h.values==[2,4]
    @test_throws ArgumentError F.lift(base,F.arrow(2,3,[1,3]),F.arrow(2,3,[3,1]))
    links=F.compose_relation([(1,2,"a"),(1,3,"b"),(1,3,"c")],[(3,5,"x"),(2,5,"y"),(3,6,"z")])
    @test length(links[1,5])==3 && length(links[1,6])==2
    check=F.quantify(1:3,[(1,1),(1,2),(2,1)],[1],Set([1,3]))
    @test check.possible==[1,2] && isempty(check.safe) && check.failed==[1] && check.unknown==[2,3]
    @test F.quantify(1:3,[(1,1),(1,2),(2,1)],[1],Set([1,2,3])).safe==[2]
end

function gluing()
    k=F.graph(1,Tuple{Int,Int}[])
    g=F.graph(2,[(1,2),(1,2)])
    h=F.graph(2,[(2,1)])
    i=F.graph_map(k,g,[2],Int[])
    j=F.graph_map(k,h,[1],Int[])
    # A non-discrete common subgraph shares one edge occurrence, keeping
    # the two other parallel copies distinct under the induced map.
    one=F.graph(2,[(1,2)])
    cut=F.graph_map(one,g,[1,2],[2])
    link=F.graph_map(one,g,[1,2],[1])
    common=F.pushout(cut,link)
    @test common.left.edges==[1,2] && common.right.edges==[2,3]
    @test common.graph==F.graph(2,fill((1,2),3))
    @test F.descend(common,common.left,common.right).edges==[1,2,3]
    @test_throws ArgumentError F.descend(common,common.left,F.graph_map(g,common.graph,[1,2],[1,2]))
    empty=F.graph(0,Tuple{Int,Int}[])
    @test F.coproduct(empty,empty).graph==empty && F.coproduct(g,empty).graph==g
    sum=F.coproduct(g,h)
    @test sum.graph.n==4 && length(sum.graph.src)==3
    glued=F.pushout(i,j)
    @test glued.graph.n==3 && length(glued.graph.src)==3
    @test glued.left.vertices[2]==glued.right.vertices[1]
    @test length(unique(glued.left.edges))==2
    cone=F.descend(glued,glued.left,glued.right)
    @test cone.vertices==[1,2,3] && cone.edges==[1,2,3]
    alien=F.graph_map(h,g,[2,1],[1])
    @test_throws ArgumentError F.descend(glued,F.graph_map(g,g,[1,2],[1,2]),F.graph_map(h,g,[1,1],[2]))
    @test F.descend(glued,F.graph_map(g,g,[1,2],[1,2]),alien).edges==[1,2,1]
    # Deleting vertex 1 leaves an external arrow dangling, even though all
    # internal edges of the occurrence do have a matching image.
    host=F.graph(3,[(1,2),(1,2),(3,1)])
    bad=F.graph_map(g,host,[1,2],[1,2])
    @test_throws ArgumentError F.rewrite(i,j,bad)
    duplicate=F.graph_map(g,g,[1,2],[1,1])
    @test_throws ArgumentError F.rewrite(i,j,duplicate)
    ok=F.graph_map(g,g,[1,2],[1,2])
    changed=F.rewrite(i,j,ok)
    @test changed.complement.n==1 && changed.output.graph.n==2
    @test length(changed.output.graph.src)==1
    return changed
end

@testset "有标签余积、推出、识别与悬边检查、二次推出及本机对照" begin
    local_result=gluing()
    N.with_backend(N.contract()) do
        worker=N.CHANNEL[]
        n=worker.kernel.sequence
        @test gluing()==local_result
        @test worker.kernel.sequence>n
    end
end

@testset "成员实际位置重绑，按局部角色下降并保留发生身份" begin
    expected=[(0,0,1),(0,1,1),(1,0,2)]
    observed=[(0,1,1),(1,0,2),(0,0,1)]
    proof=F.bind_roles(expected,observed)
    @test proof.binding==[3,1,2]
    @test proof.elements==4 && proof.role_arrows==3
    @test proof.square && proof.retraction
    @test length(proof.projection)==6
    @test proof.identities==3
    @test proof.distinguished
    @test_throws ArgumentError F.bind_roles(expected,observed[1:2])
    @test_throws ArgumentError F.bind_roles(expected,[observed[1],observed[1],observed[2]])
    @test_throws ArgumentError F.bind_roles(expected,[(1,1,1),(1,0,2),(0,0,1)])
    @test_throws ArgumentError F.bind_roles(expected,[(0,1,1),(1,0,1),(0,0,2)])
    raw=F.measured_outputs([[(3,1),(4,1)],[(1,1),(3,2)]],["a","b","c","d"])
    @test raw.answers==[1,2] && raw.support==[1,3,3,4] && isnothing(raw.stable)
    @test F.measured_outputs([[(1,1)],[(2,1)]],["a","b"]).stable==1
    @test_throws ArgumentError F.measured_outputs([[(1,1)],Tuple{Int,Int}[]],["a"])
end

@testset "真实异答约束导出守卫修订，去掉其他读数不改变旧域" begin
    for native in (nothing,N.contract())
        N.with_backend(native;frozen=isnothing(native)) do
            first=F.restore_guard([1 2 1;1 2 5],[[1,1],[2,2]])
            @test first.ports==[1,2,3] && first.failed==(1,2)
            @test first.sources==[1,2] && first.inserted==3 && first.retained==[1,2]
            single=F.restore_guard(reshape([4,6],2,1),[1,3])
            @test single.retained==Int[] && single.inserted==1
            @test_throws ArgumentError F.restore_guard([1 1;1 1],[1,2])
            @test_throws ArgumentError F.restore_guard([1 1;2 2],[1,2])
            @test_throws ArgumentError F.restore_guard([1 1;1 2],[2,2])
            @test_throws ArgumentError F.restore_guard([1 1;-1 2],[1,2])
        end
    end
end
end

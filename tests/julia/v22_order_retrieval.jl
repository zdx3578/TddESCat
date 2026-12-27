module OrderPageTests
using Test, TddESCat, Random
const T=TddESCat
const N=T.NativeActionCategory
function sample_index(labels)
    ix=T.AssociationOrders(;digest=_->"same")
    for (a,k) in pairs(collect(T.ASSOCIATION_AXES))
        for (j,indices) in enumerate((Int[],[1],[1],[2],[1,2],[1,3],[1,2,3],[1,1,2],[1,2,3,4],[1,3,4]))
            v=T.order_value(k,"R",labels[indices])
            T.revise_order!(ix,"$a/$j",v,Dict("source"=>string(j));reads=["r$j"],indexed=j!=3)
        end
        u=T.order_value(k,"R",labels[[1]];possible=nothing)
        T.revise_order!(ix,"$a/11",u,Dict("source"=>"11");reads=["open"])
        T.close_order_domain!(ix,k,"R")
    end
    ix
end
function graph(g,op)
    n=length(g.readings)
    adj=falses(n,n)
    for (a,b) in g.edges
        adj[a,b]=true
    end
    reach=copy(adj)
    for k in 1:n, i in 1:n, j in 1:n
        reach[i,j] |= reach[i,k] && reach[k,j]
    end
    within(a,b)=op in (:prefix,:subsequence) ? T.ordered_within(a,b,op) : issubset(a,b)
    @test all((i==j || reach[i,j])==within(g.readings[i],g.readings[j]) for i in 1:n for j in 1:n)
    @test all(!any(reach[i,k] && reach[k,j] for k in 1:n) for (i,j) in g.edges)
    @test sum(length,g.sources)==10 && length(g.open)==1 && g.closed
    @test any(length(r)>=2 for r in g.sources)
    Set((a,b) for (i,j) in g.edges for a in g.sources[i] for b in g.sources[j])
end

function pages(ix,request,compressed)
    r=T.query_orders(ix,request;max_work=2,compressed,explain=true,indexed=false)
    all=NamedTuple[r]
    while r.status==:partial
        r=T.query_orders(ix,request;max_work=2,cursor=r.cursor,compressed,explain=true,indexed=false)
        push!(all,r)
        length(all)<100 || error("No progress")
    end
    all
end

@testset "六轴有界偏序、并列原件、生成边及分页" begin
    a=sample_index([1,2,3,4])
    b=sample_index([21,55,3,8])
    requests=[(value=T.order_value(k,"R",[1]),) for k in T.ASSOCIATION_AXES]
    probes=[[(;value=T.order_value(k,"R",xs;possible=u),direction,mode,use)]
             for k in T.ASSOCIATION_AXES for direction in (:above,:below)
             for (xs,u) in ((Int[],Int[]),([1],nothing),([1],[1,2]),([1,1],[1,1]))
             for mode in (k==:time ? (:default,:subsequence) : (:default,)) for use in (:recall,:unknown_use)]
    expected=[T.query_orders(a,r;explain=true,indexed=false) for r in probes]
    joined=T.query_orders(a,requests;explain=true)
    old=[pages(a,requests,c) for c in (false,true)]
    @test Set(row["source"] for row in joined.rows)==Set(string.([2,3,5,6,7,8,9,10,11]))
    N.with_backend(N.contract()) do
        @test T.query_orders(a,requests;explain=true)==joined
        @test [pages(a,requests,c) for c in (false,true)]==old
        for (r,previous) in zip(probes,expected)
            @test T.query_orders(a,r;explain=true,indexed=false)==previous
        end
        for (xs,ys,pos) in (([1,2],[2,2],1),([1,1,3],[1,2,3],2),([1,2,2],[1,2,3],3))
            vs=[T.order_value(:time,"R",x;possible=nothing) for x in (xs,ys)]
            test=only(T.native_order_bounds(N.CHANNEL[],vs,:prefix,false,:recall))
            @test test==T.order_proof(T.disproven,:different_prefix,pos)
        end
        for r in requests, mode in (r.value.axis==:time ? (:default,:subsequence) : (:default,))
            req=(;r...,mode)
            op=T.dimension_comparator(r.value.definition,mode)
            @test graph(T.order_generators(a,req),op)==graph(T.order_generators(b,req),op)
        end
        partial=T.query_orders(a,requests;max_work=1)
        @test length(T.invalidate_order_read!(a,"r2"))==6
        @test T.query_orders(a,requests;cursor=partial.cursor).status==:invalidated
        result=T.query_orders(a,requests)
        @test Set(row["source"] for row in result.rows)==setdiff(Set(row["source"] for row in joined.rows),["2"])
    end
end
end

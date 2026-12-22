using Test,TddESCat

@testset "联合移动按作用部位寻找必要接触区别" begin
    T=TddESCat
    sample(x,y,moved)=(;sample=[x,y],moved)
    evidence=[sample(1,1,true),sample(2,1,false),sample(1,2,false),sample(2,2,true)]
    query(a,b;kwargs...)=T.contact_decision(evidence,[a,b],[1:1,2:2];kwargs...)
    @test query(2,1).search.minimal==[[1,2]]
    @test query(2,1).mode=="hold" && query(2,2).mode=="move"
    @test query(3,2).mode=="unknown" && query(3,2).unbound==[1]
    @test query(2,1;limit=1).mode=="unknown"
    push!(evidence,sample(1,2,true))
    @test query(2,1).search.status=="inseparable" && query(2,1).mode=="unknown"
    # Two perfectly substitutable inputs may predict different labels
    # once they cease to coincide. Neither wins by occurrence order.
    evidence=[sample(1,1,true),sample(2,2,false)]
    @test query(1,2).search.minimal==[[1],[2]]
    @test query(1,2).mode=="unknown"
    @test query(1,1).aliases==[[1,2]] && query(1,1).mode=="move"
    @test !T.joined_translation([(2,2,1,1,3),(4,2,1,1,4)])
end

@testset "水平和竖直作用共享停步证据，但不能借用之后的回执" begin
    T=TddESCat
    function pose(x,y)
        a=zeros(UInt8,8,10)
        a[4:5,3].=4
        a[2:3,4].=4
        a[y,x]=7
        a[y+1,x]=8
        return a
    end
    index=IdDict()
    rows=NamedTuple[]
    function observe(id,f,g)
        push!(rows,(;event_id=string(length(rows)+1),command=(id,-1,-1),before=f,after=g,
             left=T.response_index!(index,f),right=T.response_index!(index,g)))
    end
    function probe(id,frame,delta)
        parts=NamedTuple[(;box=T.response_index!(index,frame).roles[(1,1,c)],kind="translation",
            mode="move",shift=delta,underlay="x",writes=[(0,0,0,1)]) for c in (7,8)]
        guard=T.contact_guard!(parts,rows,frame,(id,-1,-1))
        return (;parts,guard)
    end
    a,b,c=pose(6,6),pose(5,6),pose(5,4)
    observe(1,a,b)
    @test isnothing(probe(1,b,(-1,0)).guard)
    observe(2,b,c)
    d=pose(4,4)
    observe(1,c,d)
    first=probe(1,d,(-1,0))
    @test first.guard.mode=="unknown"
    observe(1,d,d)
    changed=probe(2,d,(0,-2))
    @test changed.guard.mode=="hold"
    @test all(p->p.mode=="hold" && isempty(p.writes) && isnothing(p.underlay),changed.parts)
    @test first.guard.mode=="unknown" && length(first.guard.sources)==3
    observe(2,d,pose(6,4))
    @test isnothing(probe(2,d,(0,-2)).guard)
end

@testset "部位局部有支持不代表全部极小解释已绑定" begin
    T=TddESCat
    evidence=[(;sample=[1,1,9],moved=true),(;sample=[2,2,9],moved=false)]
    query(a,b,c=9;kwargs...)=T.contact_decision(evidence,[a,b,c],[1:2,3:3];kwargs...)
    for (b,label) in [(1,"move"),(2,"hold")]
        @test query(3,b;require_all=false).mode==label
        partial=query(3,b)
        @test isempty(partial.unbound) && partial.unmatched==[1]
        @test partial.reason=="unbound_projection" && partial.mode=="unknown"
        @test partial.suggestion==label && [r.positions for r in partial.readings]==[[1],[2]]
        @test query(b,3).unmatched==[2] && query(b,3).mode=="unknown"
        @test query(b,b).mode==label && query(b,b).reason=="unanimous"
        @test query(b,b,0).reason=="unbound_body"
    end
    @test query(1,2).reason=="disagreement" && isnothing(query(1,2).suggestion)
    @test query(1,1;limit=1).reason=="limited"
    for order in (evidence,reverse(evidence)), x in 1:3, y in 1:3, z in 8:10
        actual=T.contact_decision(order,[x,y,z],[1:2,3:3])
        expected=z!=9 || x!=y || x==3 ? "unknown" : x==1 ? "move" : "hold"
        @test actual.mode==expected
    end
end

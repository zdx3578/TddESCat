using Test,TddESCat

@testset "同主体异果从外部方向和连续前缀反推最小条件" begin
    T=TddESCat
    function example(id,side,hist,out=6;shape=9,x=3)
        f=zeros(UInt8,7,8)
        f[4,x+1]=shape
        side==0 || (f[4,x+1+side]=2)
        after=copy(f)
        after[4,x+1]=out
        binding=T.MotionBinding(T.ColorCell[(x,3,shape)],(x,3))
        return T.AssociationExample(T.MotionExample(id,"pre-"*id,1,f,after,hist),binding,T.unknown_truth)
    end
    q=example("target",1,[2,1])
    same=example("also",1,[2,1])
    wrong=example("wrong",-1,[2,1],3)
    history=example("history",1,[3,1],3)
    held=example("novel",1,[2,1],4;shape=8,x=0)
    split=example("split",1,[4,1],4;shape=8)
    samples=[q,same,wrong,history,held,split]
    index=T.AssociationIndex()
    id(x)=T.association_instance(index,x)
    foreach(x->T.index_association!(index,x),samples)
    ids=id.(samples)
    function compute(ids;kw...)
        contrasts=T.projection_contrasts(index.orders,ids,id(q))
        T.order_context(index,ids,contrasts;kw...)
    end
    plan=compute(ids)
    @test plan.status=="covered" && length(plan.alternatives)>1
    @test plan.used==sort!(unique!([k for a in plan.alternatives for k in a.selected]))
    @test plan==compute(reverse(ids))
    @test plan.ranks[id(q)]==0 && id(held) ∉ plan.group
    @test plan.ranks[id(held)]==1  # a left-side cut is unobservable at x=0
    @test plan.ranks[id(split)]==1
    @test plan.answers[findfirst(==(id(split)),plan.tested)]==[0,2]
    @test plan.answers[findfirst(==(id(held)),plan.tested)]==[0,1]
    @test T.consensus_rank([2,0,0])==T.consensus_rank([0,0,2])==T.consensus_rank(Int[])==1
    @test T.context_rank(plan.predicates[plan.used],T.context_reading(example("inner",1,[2,1];shape=8)),[2,1])==0
    @test plan.ranks[id(wrong)]==plan.ranks[id(history)]==2
    @test Set(p.op for p in plan.predicates[plan.used])==Set([:entry_count,:command_count])
    @test all(r->length(r.deletion)==2,plan.alternatives)
    @test isempty(compute(ids;max_work=0).ranks)
    @test isnothing(compute([id(q),id(same),id(held)]))
    @test length(T.recall_associations(index,q))==length(ids)
    unknown=example("reset",1,[2,7,1],3)
    T.index_association!(index,unknown)
    @test compute([ids;id(unknown)]).status=="missing_read"
    @test isempty(compute([ids;id(unknown)]).ranks)
    other=example("same",1,[2,1],1)
    T.index_association!(index,other)
    @test compute([ids;id(other)]).status=="missing_distinction"
    @test T.context_rank(plan.predicates[plan.used],T.context_reading(q),[1])==1
    function clicked(name,offset,out)
        s=example(name,1,[],out)
        sample=T.MotionExample(name,s.sample.before_id,6,s.sample.before,s.sample.after,[],nothing,(3+offset,3))
        return T.AssociationExample(sample,s.binding,T.unknown_truth)
    end
    clicked_a,clicked_b=clicked("left",-1,6),clicked("right",1,4)
    foreach(x->T.index_association!(index,x),[clicked_a,clicked_b])
    click_ids=id.([clicked_a,clicked_b])
    result=T.order_context(index,click_ids,T.projection_contrasts(index.orders,click_ids,id(clicked_a)))
    @test only(result.predicates).op==:click_offset && result.ranks[id(clicked_b)]==2
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(clicked_a.sample)))).click==(2,3)
    @test_throws ErrorException T.index_association!(index,clicked("left",1,6))
    @test_throws ArgumentError clicked("offscreen",70,6)
    function distant(evt,x,out)
        s=example(evt,1,[2,1],out)
        s.sample.before[1,x+1]=9
        s.sample.after[1,x+1]=9
        T.index_association!(index,s)
        return id(s)
    end
    left=distant("remote-a",4,6)
    right=distant("remote-b",7,6)
    mid=distant("remote-c",5,3)
    remote=[left,right,mid]
    outer=T.order_context(index,remote,T.projection_contrasts(index.orders,remote,left))
    @test outer.status=="covered" && outer.ranks[mid]==2 && outer.ranks[right]==0
    @test only(outer.predicates)==(;op=:peer_edge,axis=1,upper=true,minimum=2,maximum=3,positive=false)
    @test T.context_rank(outer.predicates,T.context_reading(q),[2,1])==1
    @test isnothing(T.peer_edges(T.order_value(T.MEMBER_ATTRIBUTE,"stub",[(2,1,5)])))
    function shifted(name,x,offset)
        pre=zeros(UInt8,7,10)
        pre[4,x+1:x+2].=9
        after=copy(pre)
        after[4,x+1+offset]=4
        binding=T.MotionBinding(T.ColorCell[(x,3,9),(x+1,3,9)],(x,3))
        sample=T.MotionExample(name,"prior-"*name,6,pre,after,[],nothing,(x+offset,3))
        ex=T.AssociationExample(sample,binding,T.unknown_truth)
        T.index_association!(index,ex)
        return id(ex)
    end
    halves=[shifted("first",2,0),shifted("translated",5,0),shifted("flipped",2,1)]
    coarse=T.projection_contrasts(index.orders,halves,first(halves))
    @test isempty(coarse.eligible) && isempty(coarse.unresolved)
    spatial=T.contextual_endpoints(index,halves,coarse)
    @test spatial.conflicts==[last(halves)]
    context=T.order_context(index,halves,coarse)
    @test context.status=="covered" && [context.ranks[i] for i in halves]==[0,0,2]
    @test only(context.predicates[context.used]).op==:click_offset
    @test isnothing(T.order_context(index,halves[1:2],coarse))
    @test isnothing(T.contextual_endpoints(index,halves[1:1],coarse))
    if haskey(ENV,"TDDE_CONTEXT_CASE")
        records=Dict(k=>Dict(axis=>Dict("value"=>T.order_material(index.orders.records[k*"/"*axis].value))
            for axis in ("mechanism","object","time","attribute")) for k in [ids;remote;halves])
        contrasts=T.projection_contrasts(index.orders,ids,id(q))
        info=(;context=plan,contrasts,eligible=Dict(id(s)=>s.sample.event_id for s in samples))
        frames=Dict(id(s)=>[collect(r) for r in eachrow(s.sample.before)] for s in samples)
        other=(;context=outer,contrasts=T.projection_contrasts(index.orders,remote,left),
            eligible=Dict(k=>index.entries[k].sample.event_id for k in remote))
        positions=(;context,spatial,contrasts=coarse,eligible=Dict(k=>index.entries[k].sample.event_id for k in halves))
        T.atomic_json(ENV["TDDE_CONTEXT_CASE"],(;records,info,frames,other,positions))
    end
end

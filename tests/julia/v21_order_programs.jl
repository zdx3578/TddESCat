using Test,TddESCat
@testset "可执行维度在同一对象行上投影并继承上下界" begin
    T=TddESCat
    projection=T.incidence_projection([4,5])
    row(x,y,c)=("selected","contains",x,y,c)
    v=T.order_value(:object,"D/object",[row(1,2,3),row(3,4,5)];
        possible=[row(1,2,3),row(3,4,5),row(3,2,5)])
    context=(;observed_at=2,cutoff=3,bindings=Dict("event"=>"evt","instance"=>"id","subject"=>"component"),
        reads=["evt","id","before"])
    compute(d=projection,x=v;kw...)=T.evaluate_dimension(d,x;context...,kw...)
    a=compute()
    @test a.truth==T.unknown_truth && a.reason==:open_bounds
    @test a.value.known==["[2,3]","[4,5]"] && a.value.possible==["[2,3]","[2,5]","[4,5]"]
    @test T.restore_dimension(T.parse_json(T.canonical_bytes(T.dimension_material(projection))))==projection
    @test compute(;use=:plan).reason==:unsupported_use
    @test compute(;phase=:after).reason==:unavailable_phase
    @test compute(;observed_at=5).reason==:outside_prefix
    @test compute(;reads=["unrelated"]).reason==:missing_provenance
    @test compute(projection,T.order_value(:set,"D/object",[])).reason==:incompatible_definition
    @test_throws ArgumentError T.incidence_projection([true])
    @test_throws ArgumentError T.incidence_projection([2,1])
    @test_throws ArgumentError T.incidence_projection([4,4])
    @test_throws ArgumentError T.incidence_projection([6])
    @test_throws ArgumentError compute(T.DimensionDefinition(:arbitrary,:member,"incidence";
        comparison=:subset,program=T.parse_json(projection.program)))
    @test_throws ArgumentError T.DimensionDefinition(:name,:member,"incidence";uses=(:control,))
end

@testset "不同后继唤醒新维度，同动作排序保留反例、撤证、快照与读取边界" begin
    T=TddESCat
    function association(id,xy,c,out,history=Int[])
        f=zeros(UInt8,9,9)
        g=copy(f)
        for (x,y) in xy
            f[y+1,x+1]=c
            g[y+1,x+1]=out
        end
        shape=only(s for s in T.public_components(f) if first(s)[3]==c)
        return T.AssociationExample(T.MotionExample(id,"pre-"*id,1,f,g,history),
            T.MotionBinding(shape,T.anchor(shape)),T.proven)
    end
    q=association("base",[(2,2),(2,3)],3,7,[1])
    near=association("zz",[(4,4),(4,5)],3,8)
    far=association("aa",[(2,2),(2,3)],5,8)
    ix=T.AssociationIndex()
    add(x)=T.index_association!(ix,x)
    add(q)
    add(near)
    T.recall_associations(ix,q)
    @test length(ix.orders.records)==12
    add(far)
    for group in keys(ix.orders.domains)
        T.close_order_domain!(ix.orders,group...)
    end
    result=T.recall_associations(ix,q)
    @test [r.sample.event_id for r in result]==["base","zz","aa"]
    @test length(ix.orders.records)==21
    d=T.incidence_projection([5])
    ref=T.association_instance(ix,q)
    value=ix.orders.records[ref*"/"*String(d.name)].value
    @test value.known==["[3]"] && T.order_group(value) in ix.orders.closed
    match()=T.query_orders(ix.orders,[(;value)])
    first_read=match()
    @test Set(r["event"] for r in first_read.rows)==Set(["base","zz"])
    checkpoint=T.parse_json(T.canonical_bytes(T.order_checkpoint(ix.orders)))
    restored=T.restore_orders(checkpoint)
    @test T.orders_current(restored,first_read)
    @test T.canonical_bytes(T.order_checkpoint(restored))==T.canonical_bytes(checkpoint)
    edited=deepcopy(checkpoint["contents"])
    forged=only(row for row in edited["rows"] if row["id"]==ref*"/"*String(d.name))
    forged["value"]["known"]=forged["value"]["possible"]=["[0]"]
    @test_throws ArgumentError T.restore_orders(Dict("contents"=>edited,"stamp"=>T.semantic_hash(edited)))
    for indexed in (false,true),compressed in (false,true)
        found=T.query_orders(restored,[(;value)];indexed,compressed)
        @test Set(found.rows)==Set(first_read.rows) && found.reads==first_read.reads
    end
    T.recall_associations(ix,q)
    @test T.orders_current(ix.orders,first_read)
    T.invalidate_order_read!(ix.orders,"pre-aa")
    @test !T.orders_current(ix.orders,first_read)
    @test only(match().unknown)["event"]=="aa"
    T.recall_associations(ix,q)
    @test length(ix.orders.records)==18
end

@testset "检索投影覆盖所有可区分异果，保留同主体冲突和删列反例" begin
    T=TddESCat
    function sample(id,h,c,out)
        frame=zeros(UInt8,8,8)
        after=copy(frame)
        frame[3:2+h,3].=c
        after[3:2+h,3].=out
        s=T.point_component(T.public_components(frame),(2,2))
        return T.AssociationExample(T.MotionExample(id,"pre-"*id,1,frame,after,[1]),
            T.MotionBinding(s,T.anchor(s)),T.proven)
    end
    ix=T.AssociationIndex()
    current=sample("current",2,3,7)
    color=sample("color",2,4,8)
    position=sample("position",1,3,8)
    same=sample("same",2,3,8)
    larger=sample("larger",3,3,8)
    all=[current,color,position,same,larger]
    foreach(x->T.index_association!(ix,x),all)
    id(x)=T.association_instance(ix,x)
    ids=id.(all)
    plan=T.projection_contrasts(ix.orders,reverse(ids),id(current))
    @test plan==T.projection_contrasts(ix.orders,ids,id(current))
    @test plan.selected==[4,5]
    @test Set(plan.eligible)==Set(id.([color,position]))
    @test Dict(r.id=>r.reason for r in plan.unresolved)==Dict(id(same)=>"same_subject",id(larger)=>"contained_subject")
    @test Dict(d.column=>d.rival for d in only(plan.alternatives).deletions)==Dict(4=>id(position),5=>id(color))
    @test Set(id.(T.recall_associations(ix,current)))==Set(ids)
    without=filter(!=(id(position)),ids)
    @test T.projection_contrasts(ix.orders,without,id(current)).selected==[5]
    @test isempty(T.projection_contrasts(ix.orders,id.([current,same]),id(current)).selected)
end

@testset "同一查询的投影复用保留联合成员、负坐标和列删除见证" begin
    T=TddESCat
    make(x,y,c)=T.canonical_bytes(("selected","contains",x,y,c))
    a=[make(-3,0,0),make(1,2,15),make(-3,0,0)]
    b=[make(-3,2,15),make(1,0,0)]
    for columns in ((5,),(4,),(3,),(4,5),(3,5),(3,4),(3,4,5))
        compare(rows)=T.contrast_members(T.incidence_coordinates.(rows),columns)
        reference(rows)=T.project_incidence(rows,columns)
        @test issubset(compare(a),compare(b))==issubset(reference(a),reference(b))
        @test length(compare(a))==length(reference(a))
    end
    @test_throws ArgumentError T.incidence_coordinates(make(1,true,7))
    @test_throws ArgumentError T.incidence_coordinates(make(1,2,16))
end

@testset "并列极小投影共同召回，换证和删源不抹去其他方向" begin
    T=TddESCat
    function sample(id,pixels,out;history=Int[])
        frame=zeros(UInt8,8,8)
        after=copy(frame)
        for (x,y) in pixels
            frame[3+y,3+x]=3
            after[3+y,3+x]=out
        end
        s=T.point_component(T.public_components(frame),(2,2))
        return T.AssociationExample(T.MotionExample(id,"pre-"*id,1,frame,after,history),
            T.MotionBinding(s,T.anchor(s)),T.proven)
    end
    horizontal=[(0,0),(1,0)]
    q=sample("ref",[(0,0),(1,0),(0,1)],7)
    rival=sample("rival",[(0,0)],8)
    x=sample("aa",horizontal,7)
    y=sample("zz",[(0,0),(0,1)],7)
    neither=sample("bb",[(0,0)],7)
    examples=[q,rival,x,y,neither]
    index=T.AssociationIndex()
    foreach(ex->T.index_association!(index,ex),examples)
    id(e)=T.association_instance(index,e)
    ids=id.(examples)
    plan=T.projection_contrasts(index.orders,ids,id(q))
    @test [a.columns for a in plan.alternatives]==[[4],[3]] && isempty(plan.selected)
    @test all(a->only(a.deletions).rival==id(rival),plan.alternatives)
    recall()=[r.sample.event_id for r in T.recall_associations(index,q)]
    @test recall()==["ref","aa","zz","bb","rival"]
    records=index.orders.records
    projected(e,c)=id(e)*"/"*String(T.incidence_projection([c]).name)
    @test all(haskey(records,projected(e,c)) for c in 3:4 for e in examples)
    views=[records[projected(q,c)].value for c in (4,3)]
    matches=T.query_orders(index.orders,[(;value=v) for v in views];retain_matches=true)
    basis=collect(values(T.observed_orders(q,T.support_features(q.sample.before,q.binding))))
    joined=T.query_orders(index.orders,[(;value=v) for v in [basis;views]];retain_matches=true)
    _,votes=T.association_priorities(index.orders,ids,[basis;views],joined.matches)
    @test votes[id(q)]==[0,0] && votes[id(x)]==[2,0] && votes[id(y)]==[0,2]
    @test votes[id(neither)]==votes[id(rival)]==[2,2]
    @test T.consensus_rank(votes[id(x)])==T.consensus_rank(votes[id(y)])==1
    owners=Dict{Tuple,Any}()
    function guarded(src)
        ranked=T.rank_guard_sources!(owners,("scope",1,(8,8)),"effect",1,src)
        return [e.sample.event_id for e in ranked]
    end
    @test guarded([y,x,y,rival,neither,q])==["ref","aa","zz","zz","bb","rival"]
    @test guarded([x,y,q])==["ref","aa","zz"]
    @test guarded([x,y,rival,neither,q])==["ref","aa","zz","bb","rival"]
    @test only(matches.rows)["instance"]==id(q)
    restore()=T.restore_orders(T.order_checkpoint(index.orders))
    @test T.orders_current(restore(),matches)
    revised=sample("aa",horizontal,7;history=[1])
    T.index_association!(index,revised)
    @test !T.orders_current(restore(),matches)
    @test all(!haskey(records,projected(x,c)) && haskey(records,projected(y,c)) for c in 3:4)
    @test recall()==["ref","aa","zz","bb","rival"]
    @test T.order_checkpoint(restore())==T.order_checkpoint(index.orders)
    # A new horizontal counterexample rules out x but not y. Withdrawing
    # only that source reopens the horizontal direction with an unknown.
    other=sample("another",horizontal,8)
    T.index_association!(index,other)
    recall()
    @test !haskey(records,projected(q,3)) && haskey(records,projected(q,4))
    T.invalidate_order_read!(index.orders,"pre-another")
    @test "another" in recall()
    @test all(haskey(records,projected(q,c)) && !records[projected(other,c)].indexed for c in 3:4)
    @test all(only(T.query_orders(restore(),[(;value=v)]).unknown)["event"]=="another" for v in views)
    @test T.order_checkpoint(restore())==T.order_checkpoint(index.orders)
    # Re-evaluating the same immutable event cannot silently change its predecessor.
    altered=T.MotionExample("aa","different",1,x.sample.before,x.sample.after,Int[])
    @test_throws ErrorException T.index_association!(index,T.AssociationExample(altered,x.binding,x.verdict))
end

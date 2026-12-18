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

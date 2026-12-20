using Test,TddESCat

@testset "同一成员必须同时满足颜色与接触，交叠重划有独立解释" begin
    T=TddESCat
    function example(id,left)
        f=zeros(UInt8,7,9)
        f[4,3:4].=4
        f[4,5:6].=8
        f[3,left ? 3 : 6]=2
        cells=sort!(reduce(vcat,filter(g->first(g)[3] in (4,8),T.public_components(f))))
        ex=T.MotionExample(id,"pre"*id,1,f,f,[1])
        return T.AssociationExample(ex,T.MotionBinding(cells,T.anchor(cells)),left ? T.proven : T.disproven)
    end
    yes,no=example("yes",true),example("no",false)
    ctx(x)=T.observed_relation_context(x.sample.before,x.binding,x.sample.before_id)
    @test (4,2) in T.member_contact_pairs(ctx(yes),4)
    @test (4,2) ∉ T.member_contact_pairs(ctx(no),4)
    @test T.observed_neighbor_counts(ctx(yes),4)==T.observed_neighbor_counts(ctx(no),4)
    p=T.construct_relation([yes,no])
    @test any(c->"same_member_contact" in c["generators"],p.certificate["candidates"])
    for x in (example("later",true),example("other",false))
        @test T.evaluate_predicate(p,x.sample.before,x.binding,(0,0),Int[])==x.verdict
    end
    f=yes.sample.before
    a,b,c,d=yes.binding.support
    group(ms)=T.member_binding(f,ms,"preyes")
    split=group([[a,b],[c,d]])
    cross=group([[a,b,c],[b,c,d]])
    @test split.support==cross.support && T.relation_binding_identity(split)!=T.relation_binding_identity(cross)
    @test length(T.support_features(f,cross).membership)==2
    @test !isnothing(T.support_features(f,group([[a]])).subject)
    @test isnothing(group([[a],[a]])) && isnothing(group([[(0,0,0x01)]]))
    @test_throws ArgumentError T.observed_relation_context(f,cross,"future")
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(cross))))
    @test T.relation_binding_identity(restored)==T.relation_binding_identity(cross)
    before=fill(UInt8(4),1,3)
    after=copy(before)
    after[1,2]=8
    obs(frame,action)=T.PublicObservation("g","session",[frame],"NOT_FINISHED",0,2,action,[6],false)
    prev=obs(before,Dict("id"=>0))
    next=obs(after,Dict("id"=>6,"x"=>1,"y"=>0))
    regions=T.frame_regions(after)
    delta=T.region_partition_change(before,after,T.frame_regions(before),regions)
    roles=T.clicked_partition_roles(prev,next,T.ReceiptRegions("split",[regions],[1],[delta]),"prior")
    @test length(roles)==3 && allequal(r.witness.grouping for r in values(roles))
    @test only(r for r in values(roles) if r.members==[(1,0)]).witness.grouping==
        T.semantic_hash(T.member_binding(before,[[(x,0,0x04)] for x in 0:2],"prior";phase=0).grouping)
end

@testset "共同赋值保持类型和未读状态，截断后继续不能补成假见证" begin
    T=TddESCat
    factor(id,values)=(;ref=id,rows=[Dict{String,Any}("id"=>v) for v in values],complete=true)
    glue(a,b;kw...)=T.joint_bindings([factor("a",a),factor("b",b)];kw...)
    @test isempty(glue([true],[1]).rows)
    @test length(glue(Any[true,1],Any[true,1]).rows)==2
    @test !glue([nothing],[nothing]).complete && isempty(glue([nothing],[nothing]).rows)
    first=glue(Any[nothing,1],[1];max_work=2)
    last=glue(Any[nothing,1],[1];cursor=first.cursor)
    @test !last.complete && only(last.rows)["id"]===1
end

@testset "成员颜色和位置按角色保留，空集合与未识别成员分离" begin
    T=TddESCat
    f=zeros(UInt8,6,8)
    f[2,2:3].=4
    f[1,6]=4
    f[4,7]=2
    members=filter(s->first(s)[3]==4,T.public_components(f))
    sample=T.MotionExample("end","pre",1,f,f,Int[])
    function observed(ms,cells=reduce(vcat,ms;init=T.ColorCell[]))
        b=T.CountRelationBinding("test",ms,cells)
        ex=T.AssociationExample(sample,b,T.proven)
        return T.observed_orders(ex,T.support_features(f,b)).attribute
    end
    full=observed(members)
    @test full.known==["[0,1,4]","[4,0,4]"] && T.order_finite(full)
    @test observed(reverse(members)).known==full.known
    empty=observed(T.MotionShape[])
    @test T.order_finite(empty) && isempty(empty.known)
    @test !T.order_finite(observed([first(members),first(members)]))
    @test !T.order_finite(observed(members,first(members)))
    @test !T.order_finite(observed([T.ColorCell[(0,0,7)]]))
    @test T.order_truth(empty,full)==T.proven
    @test T.order_truth(full,T.order_value(:attribute,full.domain,[]))==T.unknown_truth
end

@testset "身份未知只参加可能连接，明确无此角色独立表达" begin
    T=TddESCat
    a,b,c=[T.order_value(:set,string(axis),[1]) for axis in 1:3]
    for x in (nothing,"red",T.absent_role()), y in (nothing,"red","blue",T.absent_role())
        ix=T.AssociationOrders()
        for (q,role) in ((a,x),(b,y))
            T.revise_order!(ix,q.domain,q,Dict("event"=>"e","subject"=>role))
            T.close_order_domain!(ix,q.axis,q.domain)
        end
        req=[(;value=a),(;value=b)]
        for indexed in (true,false)
            r=T.query_orders(ix,req;indexed)
            if x==y && !isnothing(x)
                @test only(r.rows)["subject"]==x && r.complete
            elseif (isnothing(x)||isnothing(y)) && !T.is_absent_role(x) && !T.is_absent_role(y)
                @test !r.complete && isempty(r.rows) && isnothing(r.conflict)
                @test only(r.unknown)["subject"]==(isnothing(x) ? y : x)
            else
                @test r.complete && r.conflict.failed==2
            end
        end
    end
    # An unbound row cannot bridge two contradictory concrete assignments.
    rows=[(;rows=[Dict("role"=>v)]) for v in ("A",nothing,"B")]
    @test T.order_join(rows,()).failed==3
    @test T.order_join(rows[1:2],()).rows==[Dict("role"=>"A")]
end

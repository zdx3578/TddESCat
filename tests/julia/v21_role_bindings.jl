using Test,TddESCat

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

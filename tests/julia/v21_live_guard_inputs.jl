using Test,TddESCat

@testset "撤证后计数、接触、多跳不能从旧行恢复确定结论" begin
    T=TddESCat
    function scene(;pixel=3,open=false)
        ref="e1"
        scope=T.RelationScope("visible-frame",ref,"components-exact","color-support-1","before")
        context=T.RelationEvaluation(scope,Dict(ref=>0,"other"=>0),1)
        role=T.BEFORE_ROLE_COLUMN
        color=T.BEFORE_COLOR_COLUMN
        function atom(name,second,rows;complete=true,event=ref)
            T.observe_relation!(context,name,[role,second],rows;event_reads=[event],domain_complete=complete)
        end
        atom("adjacent-4",role,[("s","a"),("a","b")])
        atom("color-4",color,[("s",1),("a",2),("b",pixel)];complete=!open)
        atom("member-4",role,[("s","a")])
        atom("member-color-4",color,[("a",2)])
        atom("member-contact-4",color,[("a",3)])
        atom("unused-4",color,[("s",2)];event="other")
        return (;context,subjects=Dict(4=>"s"))
    end
    function cut!(x,atom,key=nothing)
        table=x.context.atoms[atom]
        ref=isnothing(key) ? table.completion_ref : table.rows[key]
        T.withdraw_relation_premises!(x.context,[ref])
        return x
    end
    count(x)=T.observed_neighbor_profile(x,4)
    contact(x)=T.member_contact_pairs(x,4)
    routes(x)=T.invent_path_conditions([x,scene(pixel=4)],[(;verdict=T.proven),(;verdict=T.disproven)],4)
    witness=(;depth=2,pigment=3)
    for x in (scene(),cut!(scene(),"unused-4"))
        @test count(x).roles==1 && count(x).counts[3]==1
        @test (2,3) in contact(x)
        @test witness in routes(x)
    end
    for (atom,key) in (("color-4",("a",2)),("color-4",nothing),("adjacent-4",("s","a")),
                       ("adjacent-4",nothing))
        x=scene()
        @test count(x).counts[3]==1
        cut!(x,atom,key)
        @test isnothing(count(x))
        @test isempty(routes(x))
    end
    for (atom,key) in (("member-color-4",("a",2)),("member-contact-4",("a",3)),("member-4",("s","a")))
        for target in (nothing,key)
            x=cut!(scene(),atom,target)
            @test isnothing(contact(x))
            @test count(x).counts[3]==1
        end
    end
    @test isnothing(count(scene(open=true)))
    @test isempty(routes(scene(open=true)))
    x=scene()
    T.withdraw_relation_premises!(x.context,["e1"])
    @test isnothing(count(x))
    @test isnothing(contact(x))
    @test isempty(routes(x))
    @test count(scene()).counts[3]==1
    # A retractable alternative for the same colour is not a second
    # neighbour. Losing only one proof must not invalidate the result.
    x=scene()
    e=x.context
    t=e.atoms["color-4"]
    key=("a",2)
    p=t.rows[key]
    q=T.relation_witness!(e,"atom",();detail=["color-4",key],events=["other"])
    t.rows[key]=T.relation_witness!(e,"or",[p,q])
    T.withdraw_relation_premises!(e,[p])
    @test count(x).counts[3]==1 && count(x).roles==1
    @test witness in routes(x)
    T.withdraw_relation_premises!(e,[q])
    @test isnothing(count(x))
    pending=Ref(false)
    @test isempty(T.invent_path_conditions([x],[(;verdict=T.proven)],4;outstanding=pending))
    @test pending[]
    T.restore_relation_premises!(e,[q])
    @test count(x).counts[3]==1
    @test witness in routes(x)
    @test_throws ArgumentError T.restore_relation_premises!(e,[q])
    x=scene()
    x.context.sequence_by_event["e1"]=x.context.cutoff
    @test isnothing(count(x)) && isnothing(contact(x)) && isempty(routes(x))
    for role in (:prediction,:input)
        x=scene()
        t=x.context.atoms["color-4"]
        x.context.atoms["color-4"]=T.RelationTable(t.columns,t.scope,t.rows,t.enumerated,
            t.domain_complete,t.witnesses_complete,t.completion_ref,role)
        @test isnothing(count(x))
        @test isempty(routes(x))
    end
end

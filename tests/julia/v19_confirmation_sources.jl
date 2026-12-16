using Test, TddESCat

@testset "缺组、别名、授予和本次动作对象必须分别过关" begin
    T=TddESCat
    groups=Dict("a"=>"one","b"=>"two","repeated"=>"two","c"=>"three","missing"=>nothing)
    for (event,refs,verdict) in (("b",["a"],:separate),("b",["a","repeated"],:overlap),
            ("b",["a","missing"],:unknown),("absent",String[],:unknown),
            ("missing",["missing"],:overlap),("b",["repeated","absent"],:overlap))
        proof=T.assess_source_independence(groups,event,refs)
        @test proof.status==verdict
        @test T.outside_confirmation_sources(groups,event,refs)==(verdict==:separate)
    end
    @test T.assess_source_independence(groups,"missing",["a","a","absent"]).missing==["absent","missing"]
    @test !T.outside_confirmation_sources(nothing,"b",["a"])
    row=(question="alias",event="b",group="two",result="supported",source_outside=true)
    grant=(event="c",group="three")
    ok(s,g=grant)=T.control_source_outside(groups,"b",["a"],g,["main","alias"],(rows=[s],))
    @test ok(row)
    @test !ok(row,(event="repeated",group="two"))
    @test !ok(row,(event="c",group="one"))
    @test !ok(merge(row,(result="unread",)))
    @test !ok(merge(row,(result="refuted",)))
    @test !ok(merge(row,(source_outside=false,)))
    @test_throws ErrorException ok(merge(row,(event="a",)))
    agenda=T.RelationAgenda()
    merge!(agenda.confirmation_groups,Dict(1=>nothing,2=>"x",3=>"x",4=>"y"))
    @test T.known_trial_groups(agenda,1:4)==Set(["x","y"])
    @test !T.distinct_trial_groups(agenda,[1,2,4])
    @test !T.distinct_trial_groups(agenda,[2,3])
    @test T.distinct_trial_groups(agenda,[2,4])
end

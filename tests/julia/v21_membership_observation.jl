using Test,TddESCat

function observer_fixture(;source="step",caller=:effect_condition)
    T=TddESCat
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"membership-observation",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    data=T.relation_atom!(sig,"index",[("Integer","before"),("Integer","before")])
    term=T.relation_project!(sig,data,[0])
    compiled=T.prepare_relation_query(term.term,sig;slots=["SceneBefore"])
    function observed(event=source)
        scope=T.RelationScope("visible-frame",event,"ordinary","bound","before")
        e=T.RelationEvaluation(scope,Dict(event=>1),2)
        table=T.observe_relation!(e,"index",fill(("Integer","before"),2),[(3,2),(4,4)];event_reads=[event],domain_complete=true)
        return (;e,table)
    end
    program=T.synthesize_row_handler([T.handler_snapshot([T.handler_proof((3,),"p")])],(T.handler_condition(),))
    h=T.VerifiedRowHandler(program.program)
    family=T.member_family(compiled)
    sample(i,warm,price;group="g$i",event="e$i",equivalent=true,observe=10,tag=caller)=
        T.member_sample(family,h.program.definition,event,group,(warm,false,true,false,false),
            200+price,200,observe;equivalent,caller=tag,order=i)
    training=[sample(1,false,90),sample(1,true,-20),sample(2,false,100),sample(2,true,-15)]
    validation=[sample(3,false,65),sample(3,true,-55),sample(4,false,85),sample(4,true,-40)]
    groups=Dict("e$i"=>"g$i" for i in 1:4)
    groups[source]="fresh"
    return (;compiled,observed,h,family,sample,training,validation,groups)
end

@testset "反号样本才要求增加读数，确认先按来源聚合" begin
    T=TddESCat
    (;compiled,observed,h,family,sample,training,validation,groups)=observer_fixture()
    d=T.discover_member_observer(training)
    @test d.status==:candidate && d.program.fields==("retained_term",) && length(d.witness)==1
    @test T.member_prevision(d.program,(true,)).choice==:direct
    @test T.member_prevision(d.program,(false,)).choice==:demand
    @test T.member_prevision(d.program,()).choice==:uncovered
    @test T.discover_member_observer(training[1:2:3]).program.fields==()
    @test T.discover_member_observer(NamedTuple[]).status==:no_opportunity
    @test T.discover_member_observer(training;max_work=1).status==:work_limit
    @test T.discover_member_observer([training;sample(3,true,10;equivalent=false)]).status==:counterexample
    @test T.discover_member_observer([training;sample(3,true,10;tag=:repair_transfer)]).status==:incomparable
    @test_throws ArgumentError sample(1,true,20;group="")
    @test_throws ArgumentError sample(1,true,20;tag=:certificate)
    repeated=[fill(sample(1,false,100),1000);sample(2,false,-90)]
    @test T.member_average(repeated).ns==-5
    check=T.member_challenge(d.program,validation)
    @test check.status==:verified && only(check.approved).ns==65 && check.mistaken==check.missed==0
    @test T.member_challenge(d.program,[sample(3,true,90),sample(3,false,-40)]).status==:no_verified_saving
    @test T.member_challenge(d.program,[sample(3,false,85;observe=90)]).status==:no_verified_saving
    for bad in (sample(2,false,85;group="later"),sample(3,false,85;group="g1"),sample(3,false,85;event="e1"))
        @test T.member_challenge(d.program,[bad]).status==:overlap
        @test_throws ArgumentError T.MemberPermit(h,training,[bad])
    end
    permit=T.MemberPermit(h,training,validation)
    @test T.current_member_permit(permit,groups,"step",5)
    @test permit.origins==Tuple("e$i"=>"g$i" for i in 1:4)
    @test permit.prices[1].approved==65 && permit.prices[2].predicted<0
    for ref in ("step","fresh","g1","g4","e1","e4")
        @test !T.current_member_permit(permit,groups,"step",5,Set([ref]))
    end
    @test T.current_member_permit(permit,groups,"step",5,Set(["sibling"]))
    @test !T.current_member_permit(permit,groups,"step",4)
    @test !T.current_member_permit(permit,groups,"e3",5)
    @test !T.current_member_permit(permit,merge(groups,Dict("step"=>"g3")),"step",5)
    delete!(groups,"e2")
    @test !T.current_member_permit(permit,groups,"step",5)
    (;e,table)=observed()
    request=T.checked_relation_request(compiled,e,:filter;target=3)
    @test T.member_fields(request,e,compiled)==(false,false,true,false,false)
    @test isempty(e.postings) && isempty(e.reads)
    @test T.member_recommendation(permit,compiled,e,request,:effect_condition).choice==:demand
    @test T.member_recommendation(permit,compiled,e,request,:operand_screen).choice==:incomparable
    verdict=T.member_proposition(T.relation_demand(compiled,e,h;pattern=(3,)),e)
    @test verdict.answer.verdict==T.proven && T.relation_support(e,verdict.answer.witness).valid
    @test isempty(e.expressions)
    T.requested_relation_truth(compiled,e,3)
    @test T.member_recommendation(permit,compiled,e,request,:effect_condition).choice==:direct
    T.withdraw_relation_premises!(e,[table.rows[(3,2)]])
    @test T.member_fields(request,e,compiled)[4]
    verdict=T.member_proposition(T.relation_demand(compiled,e,h;pattern=(3,)),e)
    @test verdict.answer.verdict==T.unknown_truth && isnothing(verdict.answer.witness)
end

@testset "有资格的真假用途才进入按需路径，撤证与重新绑定停止采用" begin
    T=TddESCat
    (;compiled,observed,h,family,sample,training,validation,groups)=observer_fixture()
    permit=T.MemberPermit(h,training,validation)
    service=T.MemberRouter(groups,5,[permit])
    @test_throws ArgumentError T.MemberRouter(groups,5,[permit,permit])
    log=NamedTuple[]
    (;e,table)=observed()
    run(;caller=:effect_condition,kwargs...)=T.requested_relation_truth(compiled,e,3;caller,kwargs...)
    Base.ScopedValues.with(T.MEMBER_ROUTER=>service,T.RELATION_REQUEST_TRACE=>log) do
        @test run().verdict==T.proven
        @test last(log).route==:demand && last(log).work.handler.physical.produced==1
        @test isempty(e.expressions)
        @test run(;read_set=empty(e.reads)).verdict==T.proven && last(log).route==:direct
        @test run(;count_reads=NamedTuple[]).verdict==T.proven && last(log).route==:direct
        @test run(;caller=:certificate).verdict==T.proven && last(log).route==:direct
        @test run().verdict==T.proven && last(log).work.handler.choice=="direct"
        @test_throws ArgumentError run(;caller=:unclaimed)
        delete!(service.groups,"e2")
        @test run().verdict==T.proven && last(log).work.handler.choice=="expired"
        @test !fetch(@async T.membership_route_live())
    end
    env=observed().e
    @test_throws ErrorException T.compare_member_methods(compiled,env,env,3,h;group="test",order=5)
    duplicate=deepcopy(env)
    for (i,key) in enumerate((3,0))
        pair=T.compare_member_methods(compiled,env,duplicate,key,h;group="test",order=i,demand_first=isodd(i))
        @test pair.status==:measured && pair.row.features[1]==(i==2)
        @test pair.pull.result.verdict==(i==1 ? "proven" : "disproven")
    end
end

@testset "字段遮蔽、来源隔离与冷表输入检查" begin
    T=TddESCat
    (;compiled,observed,h,training,validation,groups)=observer_fixture()
    @test_throws ArgumentError T.MemberPermit(h,training,validation;seeds=((;event="e0",group="g1"),))
    @test_throws ArgumentError T.MemberPermit(h,training,validation;seeds=((;event="e4",group="new"),))
    @test_throws ArgumentError T.discover_member_observer(training;available=("after",))
    @test_throws ArgumentError T.discover_member_observer(training;available=("active_cut","active_cut"))
    short=T.MemberPermit(h,training,validation;available=(),seeds=((;event="e0",group="g0"),))
    @test isempty(short.program.fields) && length(short.approval.approved)==1
    @test !T.current_member_permit(short,groups,"step",5)
    @test length(short.prices)==1 && only(short.prices).key==()
    groups["e0"]="g0"
    @test T.current_member_permit(short,groups,"step",5)
    @test !T.current_member_permit(short,groups,"step",5,Set(["g0"]))
    (;e,table)=observed()
    other=deepcopy(e)
    delete!(other.atoms["index"].rows,(4,4))
    @test_throws ErrorException T.compare_member_methods(compiled,e,other,3,h;group="fresh",order=6)
    other=deepcopy(e)
    T.withdraw_relation_premises!(other,[table.rows[(4,4)]])
    @test_throws ErrorException T.compare_member_methods(compiled,e,other,3,h;group="fresh",order=6)
    @test isempty(e.postings) && isempty(e.reads) && isempty(e.expressions)
    for mode in (:baseline,:restored,:observe,:combined)
        ctx=deepcopy(e)
        service=T.MemberRouter(groups,7,[short];mode)
        logs=NamedTuple[]
        Base.ScopedValues.with(T.MEMBER_ROUTER=>service,T.RELATION_REQUEST_TRACE=>logs) do
            r=T.requested_relation_truth(compiled,ctx,3;caller=:effect_condition)
            @test r.verdict==T.proven
            @test only(logs).route==(mode==:combined ? :demand : :direct)
            @test only(logs).work.handler.choice==(mode in (:observe,:combined) ? "demand" : string(mode))
        end
    end
end

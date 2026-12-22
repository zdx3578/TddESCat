using Test, TddESCat

@testset "只有先前读到的成员区别能在下一张原图上形成预测" begin
    T=TddESCat
    function frame(left;right=10,command=1,session="s",level=0)
        pixels=zeros(UInt8,6,14)
        pixels[3:4,left+1:right+1].=3
        T.PublicObservation("g",session,[pixels],"NOT_FINISHED",level,1,Dict("id"=>command),[1,2,7],false)
    end
    function step(i;action=1)
        Dict{String,Any}("sequence"=>i,"before_ref"=>"e$(i-1)","event_id"=>"e$i","completion"=>"confirmed",
            "response_blob"=>"b$i","action"=>Dict("id"=>action))
    end
    index=T.DependencyIndex()
    known=Set{String}()
    groups=Dict("e$i"=>"g$i" for i=1:14)
    function read(index,obs,i;command=1,isolated=false,existing=known)
        T.member_forecast(index,existing,obs,"e$(i-1)",Dict("id"=>command);isolated)
    end
    function pay!(idx,i,b,a,forecast;assigned=groups)
        T.settle_members!(idx,b,a,step(i;action=a.action["id"]),assigned,forecast)
    end
    @test isnothing(read(index,frame(0),2))
    lesson=pay!(index,2,frame(0),frame(1),nothing)
    @test lesson.mixed==1 && length(lesson.records)==1
    generation=index.generation
    @test pay!(index,2,frame(0),frame(1),nothing)==lesson
    @test index.generation==generation
    @test_throws ErrorException T.settle_members!(index,frame(0),frame(1),
        merge(step(2),Dict("response_blob"=>"changed")),groups,nothing)
    origin=only(lesson.records)
    @test only(origin.model.tests)==(axis=2,limit=0,edge=(10,2,3))
    @test origin.changed==2 && origin.total==22 && origin.model.target==0
    @test origin.witness==(edited=(0,2),held=(1,2))
    @test isnothing(read(index,frame(1),3;command=2))
    @test isnothing(read(index,frame(1),3;isolated=true))
    @test isnothing(read(index,frame(1;session="foreign"),3))
    @test isempty(read(index,frame(1;right=9),3).readings)
    held=deepcopy(index)
    T.invalidate_dependents!(held,["e1"])
    @test isnothing(read(held,frame(1),3))

    forecast=read(index,frame(1),3)
    f=only(forecast.readings)
    @test T.member_reads(forecast)==["e1","e2"]
    record=Dict{String,Any}("unclaimed_version"=>5,"member_forecast"=>forecast,"command_id"=>"c3",
        "before_ref"=>"e2","action"=>Dict("id"=>1))
    choice=(;action=record["action"],source=:base,question="q",control=false)
    ticket=T.receipt_dispatch_inputs(record,"hash","e2",nothing,choice).decision_record
    @test T.check_member_permissions(index,ticket,choice.action,"e2")===nothing
    @test T.check_scoped_dispatch(T.parse_json(T.JSON.json(record)),ticket)==0
    @test_throws ErrorException T.check_member_permissions(held,ticket,choice.action,"e2")
    @test_throws ErrorException T.check_member_permissions(index,ticket,choice.action,"e1")
    @test f.partition.size==20 && f.partition.selected==2 && allunique(f.partition.members)
    suppressed=read(index,frame(1),3;existing=Set(f.partition.members))
    @test isempty(suppressed.readings) && suppressed.known==[f.parent]
    @test isempty(read(index,frame(10),3).readings)
    @test_throws ErrorException pay!(deepcopy(index),3,frame(2),frame(3),forecast)
    @test_throws ErrorException pay!(held,3,frame(1),frame(2),forecast)
    @test_throws ErrorException pay!(deepcopy(index),3,frame(1),frame(2;command=2),forecast)
    unknown=pay!(deepcopy(index),3,frame(1),frame(2;level=1),forecast)
    @test only(unknown.answers).result=="unread" && isempty(unknown.records) && isempty(unknown.retired)
    outcome=pay!(index,3,frame(1),frame(2),forecast)
    hit=only(outcome.answers)
    @test hit.result=="supported" && hit.losses==(computed=0,held=2,whole=18)
    @test hit.groups==["shared_group"] && !hit.independent
    next=read(index,frame(2),4)
    @test only(only(next.readings).proofs).id==origin.id
    missing=pay!(deepcopy(index),4,frame(2),frame(3),next;assigned=Dict("e4"=>"g4"))
    @test only(missing.answers).groups==["missing_group"]
    valid=pay!(deepcopy(index),4,frame(2),frame(3),next)
    @test only(valid.answers).independent
    alternative=deepcopy(index)
    T.invalidate_dependents!(alternative,["e1"])
    @test T.member_reads(read(alternative,frame(2),4))==["e2","e3"]
    T.invalidate_dependents!(alternative,["e3"])
    @test isnothing(read(alternative,frame(2),4))
    rejection=pay!(index,4,frame(2),frame(2),next)
    @test only(rejection.answers).result=="refuted"
    @test only(rejection.retired).definition==origin.definition
    @test isnothing(read(index,frame(2),5))
    pay!(index,5,frame(2),frame(3),nothing)
    @test isnothing(read(index,frame(3),6))
    pay!(index,6,frame(3),frame(2;command=7),nothing)
    @test isnothing(read(index,frame(2;command=7),7))
    pay!(index,7,frame(2;command=7),frame(1),nothing)
    @test isnothing(read(index,frame(1),8))

    # Competing rules induce incompatible extents on one visible component.
    active=T.DependencyIndex()
    pay!(active,2,frame(0),frame(1),nothing)
    pay!(active,3,frame(1),frame(3),nothing)
    conflict=read(active,frame(3),4)
    @test length(conflict.conflicts)==1 && isempty(conflict.readings)

    # Recovery must replay the prefix in order, not the final effective set.
    resumed=T.member_history()
    bank=T.DependencyIndex()
    receipts=Dict{String,String}()
    for n in 2:5
        b=frame(min(n-2,2))
        a=frame(min(n-1,2))
        receipts["e$n"]="g$n"
        f=read(bank,b,n)
        decision=Dict{String,Any}()
        isnothing(f) || (decision["member_forecast"]=T.parse_json(T.JSON.json(f)))
        outcome=pay!(bank,n,b,a,f;assigned=receipts)
        posted=Dict("member_concepts"=>T.parse_json(T.JSON.json(outcome)),
            "coverage"=>Dict("confirmation_group"=>"g$n"))
        if n==3
            @test_throws ErrorException T.verify_member_record!(deepcopy(resumed),b,a,step(n),Dict(),posted)
            tampered=deepcopy(posted)
            tampered["member_concepts"]["answers"][1]["losses"]["held"]+=1
            @test_throws ErrorException T.verify_member_record!(deepcopy(resumed),b,a,step(n),decision,tampered)
        end
        T.verify_member_record!(resumed,b,a,step(n),decision,posted)
        @test T.verify_member_index(bank,resumed)===nothing
    end
    delete!(bank.owners,T.MEMBER_CURSOR)
    @test_throws ErrorException T.verify_member_index(bank,resumed)
end

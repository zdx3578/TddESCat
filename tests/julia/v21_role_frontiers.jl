using Test,TddESCat

@testset "同类支撑分歧产生边界读者，独立撤证与恢复" begin
    T=TddESCat
    cmd(i)=Dict("id"=>i%2+1)
    function frame(n;level=0,step=n,flip=false)
        m=zeros(UInt8,7,18)
        m[3,2+n:16].=3
        m[5,2:16].=5
        flip && (m[5,3]=0)
        T.PublicObservation("game","session",[m],"NOT_FINISHED",level,3,cmd(step),[1,2],false)
    end
    event(n)=Dict{String,Any}("sequence"=>n,"event_id"=>"e$n","before_ref"=>"e$(n-1)",
        "completion"=>"confirmed","response_blob"=>"r$n","action"=>cmd(n))
    forecast(index,n;obs=frame(n-1))=T.frontier_forecast(index,obs,"e$(n-1)",cmd(n))
    groups=Dict("e$i"=>"e$i" for i in 0:12)
    function pay(index,n,f;obs=frame(n),g=groups,isolated=false)
        return T.settle_frontiers!(index,frame(n-1),obs,event(n),g,f;isolated)
    end
    index=T.DependencyIndex()
    @test isnothing(forecast(index,1))
    one=pay(index,1,nothing)
    @test one.readable && one.opportunities==1 && one.ambiguous==0
    @test pay(index,1,nothing)==one
    @test_throws ErrorException pay(index,1,nothing;obs=frame(1;flip=true))
    q=forecast(index,2)
    @test T.frontier_reads(q)==["e0","e1"]
    @test only(q.readings).mode=="probe"
    @test [r.selected for r in only(q.readings).roles]==[1,0]
    @test only(first(only(q.readings).roles).links)==(37,38,0)
    @test isnothing(T.frontier_forecast(index,frame(1),"e1",Dict("id"=>7)))
    @test isnothing(T.frontier_forecast(index,frame(1),"e1",cmd(2);isolated=true))
    @test isnothing(T.frontier_forecast(index,frame(1),"another",cmd(2)))
    @test_throws ErrorException forecast(index,2;obs=frame(1;flip=true))
    @test_throws ErrorException pay(index,2,nothing)
    broken=deepcopy(q)
    empty!(first(only(broken.readings).roles).links)
    @test_throws ErrorException pay(deepcopy(index),2,broken)
    detached=forecast(index,2)
    empty!(first(only(detached.readings).roles).links)
    @test_throws ErrorException pay(index,2,detached)
    @test forecast(index,2)==q
    @test !pay(deepcopy(index),2,q;obs=frame(2;level=1)).readable
    alias=deepcopy(index)
    @test only(pay(alias,2,q;g=merge(groups,Dict("e2"=>"e1"))).answers).result=="unread"
    @test isnothing(forecast(alias,3))
    receipt=only(pay(index,2,q).answers)
    @test receipt.result=="supported" && receipt.check.split && receipt.check.misses==0
    @test receipt.learned.events==["e0","e1","e2"]
    receipt.learned.groups[2]="substitution"
    receipt=only(pay(index,2,q).answers)
    @test receipt.learned.groups==["e0","e1","e2"]
    @test_throws ErrorException pay(index,2,q;g=merge(groups,Dict("e1"=>"alias")))
    @test_throws ErrorException T.settle_frontiers!(index,frame(1;flip=true),frame(2),event(2),groups,q)
    q=forecast(index,3)
    @test only(q.readings).mode=="prediction" && only(q.readings).proof==receipt.learned
    @test only(pay(index,3,q).answers).independence=="shared_group"
    for i in 4:5
        pred=forecast(index,i)
        rec=only(pay(index,i,pred).answers)
        @test rec.result=="supported" && rec.check.misses==0
        @test rec.independence==(i==4 ? "shared_group" : "separate")
    end
    q=forecast(index,6)
    @test T.frontier_reads(q)==["e0","e1","e2","e4","e5"]
    record=Dict{String,Any}("unclaimed_version"=>9,"frontier_forecast"=>q)
    @test isnothing(T.check_member_permissions(index,record,cmd(6),"e5";obs=frame(5)))
    @test_throws ErrorException T.check_member_permissions(index,Dict("unclaimed_version"=>9),
        cmd(6),"e5";obs=frame(5))
    @test_throws ErrorException T.check_member_permissions(index,merge(record,Dict("unclaimed_version"=>8)),
        cmd(6),"e5";obs=frame(5))
    peer=deepcopy(index)
    T.invalidate_dependents!(peer,["e0"])
    @test only(forecast(peer,6).readings).proof.sequence==3
    @test_throws ErrorException pay(peer,6,q)
    T.invalidate_dependents!(peer,["e2","e3"])
    @test only(forecast(peer,6).readings).mode=="probe"
    counter=only(pay(index,6,q;obs=frame(6;flip=true)).answers)
    @test counter.result=="refuted" && counter.check.misses==1
    @test index.owners[counter.learned.id].origin.kind==:frontier_refutation
    @test T.frontier_proof(index,receipt.learned.definition,"e5","e6")==("retired",nothing)
    restored=deepcopy(index)
    T.invalidate_dependents!(restored,[counter.learned.id])
    @test first(T.frontier_proof(restored,receipt.learned.definition,"e5","e6"))=="prediction"
    @test T.verify_member_index(deepcopy(index),(;index))===nothing
    @test_throws ErrorException T.verify_member_index(index,nothing)

    # Re-read wire records into a fresh index. A valid final snapshot cannot
    # excuse a missing frozen row or a revised result inside the history.
    actual=T.DependencyIndex()
    recovered=T.member_history()
    known=Set{String}()
    live=Dict{String,Union{Nothing,String}}()
    decode(x)=T.parse_json(T.JSON.json(x))
    for n in 1:7
        obs,after=frame(n-1),frame(n)
        before,ref="e$(n-1)","e$n"
        projected=T.member_forecast(actual,known,obs,before,cmd(n);revise=true,reuse=true)
        issued=T.frontier_forecast(actual,obs,before,cmd(n))
        decision=Dict{String,Any}("unclaimed_version"=>9)
        isnothing(projected) || (decision["member_forecast"]=projected)
        isnothing(issued) || (decision["frontier_forecast"]=issued)
        live[ref]=ref
        parts=T.frame_regions(last(obs.frames))
        member=T.settle_members!(actual,obs,after,event(n),live,projected;parts,revise=true,reuse=true)
        fronts=T.settle_frontiers!(actual,obs,after,event(n),live,issued;parts,next_parts=T.frame_regions(last(after.frames)))
        report=decode((;member_concepts=member,role_frontiers=fronts,coverage=(confirmation_group=ref,)))
        ticket=decode(decision)
        recover(h,d,r)=T.verify_member_record!(h,obs,after,event(n),d,r)
        if n==6
            missing=deepcopy(ticket)
            delete!(missing,"frontier_forecast")
            @test_throws ErrorException recover(deepcopy(recovered),missing,report)
            altered=deepcopy(report)
            only(altered["role_frontiers"]["answers"])["independence"]="missing_group"
            @test_throws ErrorException recover(deepcopy(recovered),ticket,altered)
        end
        @test recover(recovered,ticket,report)===nothing
        @test T.verify_member_index(actual,recovered)===nothing
    end
end

@testset "外邻意见不一时不生成唯一颜色预测" begin
    T=TddESCat
    current=zeros(UInt8,6,9)
    current[3,3:7].=3
    current[5,3:7].=4
    current[3,2]=1
    current[2,3]=2
    current[5,2]=1
    current[4,3]=2
    old=copy(current)
    old[3,2]=old[2,3]=3
    result=T.frontier_cohorts(old,current,T.color_components(current))
    @test result.ambiguous==1 && isempty(result.cohorts)
    @test isempty(T.frontier_cohorts(current,current,T.frame_regions(current)).cohorts)
end

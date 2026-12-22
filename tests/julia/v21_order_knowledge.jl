using Test,TddESCat

@testset "同一完整动作先读许可再消费，跨游戏只给预测与待验问题" begin
    T=TddESCat
    click=Dict("id"=>6,"x"=>2,"y"=>2)
    function view(game,c;first=false)
        f=zeros(UInt8,5,7)
        f[3,3]=c
        T.PublicObservation(game,"local",[f],"NOT_FINISHED",0,2,first ? Dict("id"=>0) : click,[1,2,6,7],false)
    end
    function paid(state,request,before,c,ref)
        entry=(event=Dict("before_ref"=>state.before,"event_id"=>ref),observation=view(state.game,c))
        return T.settle_role_orders!(state,request,before,entry)
    end
    function imported()
        history=T.RebindingHistory("one-11","before")
        before=view(history.game,1;first=true)
        request=T.preaction_orders(history,before,click,history.before)
        return merge(only(paid(history,request,before,2,"paid")),(group="paid",))
    end
    origin=imported()
    item=T.order_study("two-99",[origin,origin])
    @test item.manifest.data.rows==1 && item.manifest.receipt.status==:read
    @test_throws ArgumentError T.order_study("one-22",[origin])
    @test T.order_study("other",[merge(origin,(group=nothing,))]).manifest.missing==1
    duplicate=T.order_study("other",[merge(origin,(group="unrelated",))])
    @test duplicate.manifest.repeated==1 && isnothing(duplicate.manifest.prior)
    @test T.order_study("other",[origin];invalid=Set([("one-11","paid")])).manifest.data.rows==0
    history=T.RebindingHistory("two-99","first")
    first=view(history.game,8;first=true)
    request=T.preaction_orders(history,first,click,history.before)
    staged=T.propose_order_study(item,request,1)
    claim=only(staged.claims)
    moved=merge(only(staged.frozen.proposals),(compatible=Int[],))
    @test !T.verify_order_projection(item.library,only(request.roles),moved).all_hits
    @test staged==T.propose_order_study(item,request,1)
    @test staged.call.receipt.purpose==:computation && claim.test.receipt.purpose==:deduction
    @test claim.external==claim.combined==:replaced && isnothing(claim.baseline.value)
    @test claim.question.receipt.purpose==:question
    alone=T.propose_order_study(T.order_study("two-99",[]),request,1)
    @test alone.call.status==:missing_premise && isnothing(only(alone.claims).combined)
    aborted=T.order_study("two-99",[origin])
    T.invalidate_dependents!(aborted.book.index,[aborted.manifest.prior.id])
    @test T.propose_order_study(aborted,request,1).call.status==:withdrawn
    rows=paid(history,request,first,8,"second")
    report=T.review_order_study!(item,staged,rows,"second")
    @test report==T.review_order_study!(item,staged,rows,"second")
    @test only(report.reviews).result==:conflict && only(report.results).fresh
    @test_throws ErrorException T.review_order_study!(item,staged,rows,"changed")
    @test_throws ErrorException T.propose_order_study(item,request,1)
    before=view(history.game,8)
    next=T.preaction_orders(history,before,click,history.before)
    trial=T.propose_order_study(item,next,2)
    @test only(trial.claims).baseline.value==:retained
    @test only(trial.claims).combined==:retained
    @test isnothing(only(trial.claims).external)
    cloned=deepcopy(item)
    @test_throws ErrorException T.review_order_study!(cloned,merge(trial,(sequence=1,)),rows,"second")
    second=paid(history,next,before,8,"third")
    @test !only(T.review_order_study!(item,trial,second,"second").results).fresh
    @test sum(length,values(item.local_rows))==1
    @test isempty(item.pending)
    T.invalidate_dependents!(item.book.index,[item.manifest.program.id])
    @test all(r->r.id in item.book.index.invalid,[staged.call.receipt,claim.test.receipt,claim.question.receipt])
    @test item.manifest.prior.id ∉ item.book.index.invalid
    @test T.review_order_study!(item,staged,rows,"second")==report
end

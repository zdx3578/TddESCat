using TddESCat,Test

@testset "先前变化、局内同址与外局独立纠正逐用途交付" begin
    T=TddESCat
    target="held-01"
    function row(g;v=:replaced,past=1)
        (;game=g,parents=[g*"e"],ancestry=[g*"first"],before=g*"e",root=g*"r",event=g*"n",
            group=g*"n",views=[g*"old",g*"new"],point=false,site=(0,0),columns=(7,1,1,5,past,0),value=v)
    end
    items=[row("a"),row("b")]
    function study(records=items)
        T.revision_study(T.transition_library(target,records))
    end
    frame=fill(UInt8(2),4,4)
    changed=fill(UInt8(3),4,4)
    action=Dict("id"=>2)
    obs(f,a)=T.PublicObservation(target,"trial",[f],"NOT_FINISHED",0,3,a,[1,2],false)
    state=T.TransitionHistory(target,"first")
    history=T.RebindingHistory(target,"first")
    function prepare(f,code)
        a=Dict("id"=>code)
        q=T.preaction_orders(history,obs(f,action),a,state.before)
        p=T.transition_inputs!(state,q,f)
        return q,p
    end
    function settle(q,p,f,after,event,group=event)
        entry=(;event=Dict("event_id"=>event,"before_ref"=>q.before),observation=obs(after,p.action))
        rows=T.settle_role_orders!(history,q,obs(f,action),entry)
        return T.settle_transition_inputs!(state,p,f,rows,group)
    end
    base=study()
    q,p=prepare(frame,1)
    first=T.revision_trial!(base,state,p)
    @test only(first.answers).status==:no_history
    @test all(isnothing(getproperty(only(first.answers),k)) for k in (:recent,:prior,:local_only,:combined))
    @test_throws ErrorException T.revision_paid!(base,state,first,(;event="second"))
    one=settle(q,p,frame,frame,"second")
    @test T.revision_paid!(base,state,first,one).readable
    q,p=prepare(frame,2)
    offer=T.revision_trial!(base,state,p)
    @test offer==T.revision_trial!(base,state,p)
    a=only(offer.answers)
    @test (a.recent,a.prior,a.local_only,a.combined)==(:retained,:replaced,:retained,:replaced)
    @test a.status==:external_change && a.correction.families==["a","b"]
    @test offer.raw.call.receipt.id in offer.call.receipt.reads
    @test offer.call.receipt.purpose==:computation
    for records in (NamedTuple[],[items[1]],[items;row("other";v=:partial)])
        no=T.revision_trial!(study(records),state,p)
        @test only(no.answers).combined==:retained
    end
    mixed=T.revision_trial!(study([items[1],row("b";past=2)]),state,p)
    @test only(mixed.answers).prior==:replaced && only(mixed.answers).status==:unsupported_binding
    gone=deepcopy(base)
    T.invalidate_dependents!(gone.upstream.book.index,[gone.upstream.manifest.prior.id])
    @test offer.call.receipt.id in gone.upstream.book.index.invalid
    revoked=study()
    T.invalidate_dependents!(revoked.upstream.book.index,[revoked.upstream.manifest.prior.id])
    @test only(T.revision_trial!(revoked,state,p).answers).combined==:retained
    two=settle(q,p,frame,changed,"third")
    @test_throws ErrorException T.revision_paid!(base,state,merge(offer,(answers=nothing,)),two)
    @test_throws ErrorException T.revision_paid!(base,state,offer,merge(two,(group="alias",)))
    @test !T.revision_paid!(gone,state,offer,two).live
    pay=T.revision_paid!(base,state,offer,two)
    @test pay.live && pay.readable
    @test T.revision_paid!(base,state,offer,two)==pay
    @test_throws ErrorException T.revision_paid!(base,state,offer,merge(two,(event="else",)))
    @test_throws ErrorException T.revision_trial!(base,state,p)
    q,p=prepare(changed,1)
    recent=T.revision_trial!(base,state,p)
    shadow=T.revision_trial!(study([row("a";v=:retained),row("b";v=:retained)]),state,p)
    @test only(shadow.answers).prior==:retained && only(shadow.answers).combined==:replaced
    @test only(recent.answers).status==:recent_change
    @test isempty(only(recent.witnesses))
    T.revision_paid!(base,state,recent,settle(q,p,changed,changed,"fourth"))
    q,p=prepare(changed,2)
    answer=T.revision_trial!(base,state,p)
    @test only(answer.answers).status==:local_change && only(answer.answers).combined==:replaced
    @test only(only(answer.witnesses)).event=="third"
    @test "third" in answer.call.receipt.reads
    T.revision_paid!(base,state,answer,settle(q,p,changed,changed,"fifth"))
    q,p=prepare(changed,2)
    conflict=T.revision_trial!(base,state,p)
    @test only(conflict.answers).status==:local_conflict
    @test only(conflict.answers).combined==:retained
    @test length(only(conflict.witnesses))==2
    # The local dispute can resolve without reopening the retired projection.
    withdrawn=deepcopy(base)
    T.invalidate_dependents!(withdrawn.upstream.book.index,["third"])
    @test only(T.revision_witnesses(withdrawn,p,only(p.binding))).event=="fifth"
    payment=settle(q,p,changed,changed,"sixth","fifth")
    @test !T.revision_paid!(base,state,conflict,payment).readable
    @test isempty(base.history)
    q,p=prepare(changed,2)
    @test only(T.revision_trial!(base,state,p).answers).status==:no_history
end

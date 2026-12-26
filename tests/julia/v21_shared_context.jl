module TestChangedContexts

using Test,TddESCat
const T=TddESCat

function check_both(with_relation)
    action=T.click_action((3,5))
    base=(;action,reason="uncovered")
    obligation=(;prior="earlier",previous_context="previous",context="now",appearance="profile",
                 prior_confirmed_tests=0,reads=["earlier","previous-input","here"])
    intervention=(;action,goal=nothing,candidate=(;instance="binding"),changed_context=obligation,
                   reason="distinguish_changed_object_context")
    relation=(;action,intent=:distinguish_changed_context,tests=[],reads=obligation.reads,obligation)
    service=T.ServiceRound()
    ticket=T.task_arbitration(base,nothing,intervention,with_relation ? relation : nothing,nothing;
                              program=false,continuing_contact=false,conditional=false,object_probes=true,service)
    contracts=T.freeze_question_contracts(ticket,(;action),"here",(),nothing)
    wanted=filter(c->c.source in (:relation,:intervention),contracts)
    @test length(wanted)==1+with_relation
    @test all(c->last(c.subject)==obligation && c.public_query.kind==:changed_context_response,wanted)
    @test only(c for c in contracts if c.source==:intervention).subject[6]=="now"
    @test allunique(c.question for c in wanted)
    receipt=(;event="after",window=:final,context_comparison=(;obligation.prior,obligation.previous_context,
        obligation.context,obligation.appearance,confirmed_tests=1,response_changed=false))
    for contract in wanted
        @test T.public_relation_answer(contract.public_query,receipt,"elsewhere").status==:pending
        @test T.public_relation_answer(merge(contract.public_query,(;appearance="other")),receipt,"after").status==:pending
    end
    review=T.settle_service!(service,merge(ticket,(;contracts)),
        Dict("event_id"=>"after","before_ref"=>"here","action"=>action,"completion"=>"confirmed");
        observations=(;public=receipt))
    rows=filter(r->r.source in (:relation,:intervention),review.questions)
    @test length(rows)==length(wanted)
    @test all(r->r.status==:resolved && r.reason==:context_response_observed && r.observed===false,rows)
    @test T.changed_context_gain(review,receipt.context_comparison,"after").question==first(rows).question
    @test length(service.receipts)==1
end

@testset "同一公开比较可以回答多个对象与关系问题" begin
    check_both(false)
    check_both(true)
end
end

# This example distinguishes a licence on singleton words from one on
# all nonempty words. Both evaluations use exactly the same raw input.
function contract_tests(cases)
    sample=observed(Bool[true,false],"agreement")
    steps=P.repair([sample],"agreement").history
    weak=first(steps).graph
    strong=last(steps).graph
    initial=[weak;(;symbol="complement/2/2/0",port=0,args=[length(weak)])]
    many=T.relation_example(merge(sample.view,(;domain=(2,1))),2,Bool[false])
    function lesson(x,id,old,next,epoch)
        row(k,case)=(;at=epoch+k,roots=["$id/$k"],sample=case)
        (;parent=id,training=[row(1,x)],issued=epoch+2,settled=epoch+3,
            holdout=row(3,sample),old,replacement=next,predecessor=initial)
    end
    a,b=(lesson(sample,id,initial,weak,0) for id in ("a","b"))
    first_rule=T.induce_relation_editor(a,b)
    @test first_rule.status==:generated
    c,d=(lesson(many,id,weak,strong,5) for id in ("c","d"))
    second_rule=T.induce_relation_editor(c,d;ancestor=first_rule)
    @test second_rule.status==:generated
    chain=[first_rule,second_rule]
    view=merge(sample.view,(;roles=[17]))
    bind=(;at=10,parent="unseen",roots=["root-1"])
    request(scope,v=view;consumer="agreement")=P.demand(v,consumer;bind...,scope,build="current")
    narrow=request("one")
    wide=request("nonempty")
    run_order(demands;invalid=String[],v=view)=
        T.reconstruct_editors(chain,v,initial;bind...,invalid,demands)
    passed=run_order([narrow,wide])
    @test passed.status==:generated && !passed.authority && passed.value==sample.truth
    @test passed.graph==strong && first(passed.stages).graph==weak
    first_audit,last_audit=(s.audit for s in passed.stages)
    @test first_audit.after.status==:proved && first_audit.after.report.status=="refuted"
    @test last_audit.before.status==:refuted && last_audit.after.status==:proved
    @test last_audit.before.bad==[false,true] && last_audit.after.report.status=="closed"
    earlier=run_order([wide,wide])
    @test earlier.status==:refuted && earlier.failed==1 && isempty(earlier.stages)
    @test earlier.reason.audit.after.bad==[false,true] && !hasproperty(earlier,:value)
    @test run_order([wide]).status==:unproved
    @test run_order([narrow,nothing]).status==:unproved
    @test run_order([narrow,request("unknown")]).status==:unproved
    @test run_order([narrow,request("nonempty";consumer="changed")]).status==:refuted
    stale=merge(wide,(;binding=merge(wide.binding,(;scope="one"))))
    @test run_order([narrow,stale]).status==:unproved
    for v in (merge(view,(;roles=[19])),merge(view,(;inputs=[.!only(view.inputs)])))
        @test run_order([narrow,wide];v).status==:unproved
    end
    for token in (first_audit.id,narrow.seal,"current","root-1",first_rule.id,
                  first_audit.before.application,first_audit.after.definition)
        revoked=run_order([narrow,wide];invalid=[token])
        @test revoked.status==:withdrawn && revoked.failed==1 && isempty(revoked.stages)
    end
    for token in (last_audit.id,wide.seal,second_rule.id,last_audit.before.seal,last_audit.after.application)
        revoked=run_order([narrow,wide];invalid=[token])
        @test revoked.status==:withdrawn && revoked.failed==2 && revoked.stages==passed.stages[1:1]
    end
    next=merge(many.view,(;roles=[17]))
    @test request("one",next).status==:unproved
    @test request("nonempty",merge(next,(;phase="before"))).status==:unproved
    @test request("nonempty",merge(next,(;complete=false))).status==:unproved
    for (before,after,audit) in ((initial,weak,first_audit),(weak,strong,last_audit),
                                (initial,weak,earlier.reason.audit))
        push!(cases,(;kind="contract",audit,before=P.relation(before,view,2),
            after=P.relation(after,view,2),view,bind,editor=audit.editor,scope=audit.request.binding.scope))
    end
end

module VisibleMapTests
using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const examples=[[0,0,0,0,0,0],[0,0,1,0,0,1],[0,1,0,1,0,0],[0,1,1,0,1,0],[0,1,2,0,0,1]]

function action(k,def,i,n,measured;cmd=1,group=string(i),boundary=:continuous)
    frame=zeros(UInt8,1,20)
    before=string(i-1)
    command=(cmd,-1,-1)
    seal="s"*string(i)
    issued=(;proof=(;program=def,definition="d",question="q"),before,command,seal,
        edits=[NTuple{2,Int}[],[(j,1) for j in 1:n]],
        plan=T.portfolio_plan(def,zeros(Int,20),[Int(j<=n) for j in 1:20]))
    decision_record=Dict("capability"=>issued)
    plan=T.freeze_generated_methods(k,frame,before,command,i;decision_record,version=6)
    @test T.check_method_permission(k.dependencies,plan,before,command)
    @test T.verify_revision_tasks(k)
    event=string(i)
    status=isnothing(measured) ? "open" : "settled"
    capability=(;event,before,seal,definition="d",status,values=(;totals=[measured,0,0]))
    if !isempty(plan.visible.choices)
        revoked=deepcopy(k.dependencies)
        T.invalidate_dependents!(revoked,[first(plan.visible.choices).id])
        @test_throws ErrorException T.check_method_permission(revoked,plan,before,command)
        fake=deepcopy(plan)
        empty!(fake.visible.choices)
        @test_throws ErrorException T.check_method_permission(k.dependencies,fake,before,command)
        forged=deepcopy(plan)
        forged.visible.choices[1]=merge(first(forged.visible.choices),(;port=1))
        forged=merge(forged,(;seal=T.response_digest(Base.structdiff(forged,(;forged.seal)))))
        @test_throws ErrorException T.check_method_permission(k.dependencies,forged,before,command)
    end
    q=T.settle_generated_methods!(k,plan,frame,frame,event,group;decision_record,capability,boundary)
    @test T.verify_revision_tasks(k)
    plan.visible,q.visible
end

@testset "由不同实收生成可见量投影，独立试验后接管，反例使它缩小适用域" begin
    N.with_backend(N.contract()) do
        def=T.finite_synthesis(T.portfolio_interface(),examples;work=80).program
        k=T.OnlineKnowledge()
        for i in 1:2
            @test isempty(last(action(k,def,i,i,i)).proposed)
        end
        _,initial=action(k,def,3,3,3)
        @test !isempty(initial.proposed) && isempty(initial.published)
        @test isempty(last(action(k,def,4,4,4;group="3")).published)
        @test isempty(last(action(k,def,5,5,nothing)).published)
        a,b=action(k,def,6,6,6)
        @test !isempty(a.probes) && isempty(a.choices) && !isempty(b.published)
        for corrupt in (:data,:read,:count,:omitted)
            copy=deepcopy(k)
            h=T.revision_history(copy).visible_maps
            active=first(d for d in keys(h.rules) if !isempty(h.rules[d]))
            rule=first(values(h.rules[active]))
            if corrupt===:data
                first(h.rows[active]).row[4]=0
            elseif corrupt===:omitted
                empty!(h.rules[active])
            elseif corrupt===:read
                empty!(copy.dependencies.readers[rule.trial])
            else
                key=first(keys(h.rules[active]))
                h.rules[active][key]=merge(rule,(;size=99))
            end
            @test_throws ErrorException T.verify_revision_tasks(copy)
        end
        snapshot=deepcopy(k)
        call,paid=action(k,def,7,7,7)
        @test only(call.choices).fresh && only(call.choices).expected==7
        @test only(paid.results).status===:supported
        _,stale=action(snapshot,def,7,7,7;boundary=:restart)
        @test only(stale.results).status===:unknown
        @test isempty(T.revision_history(snapshot).visible_maps.rows)
        revoked=deepcopy(k)
        T.invalidate_dependents!(revoked.dependencies,["3"])
        @test isempty(first(action(revoked,def,8,8,8)).choices)
        _,lost=action(k,def,8,8,0;cmd=2)
        @test only(lost.results).status===:refuted
        @test only(call.choices).id in k.dependencies.invalid
        @test all(x->x.published,lost.withdrawn)
        @test any(x->x.guard==1 && x.negative=="8",lost.proposed)
        @test isempty(first(action(k,def,9,9,9)).choices)
        @test only(first(action(k,def,10,10,10)).choices).guard==1
        @test isempty(first(action(k,def,11,11,0;cmd=2)).choices)
        @test isempty(first(action(k,def,12,0,0)).choices)
    end
end
end

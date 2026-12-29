module RevisionConstraintTests
using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const examples=[[0,0,0,0,0,0],[0,0,1,0,0,1],[0,1,0,1,0,0],[0,1,1,0,1,0],[0,1,2,0,0,1]]

function trial(def;third="3",version=5,settled=true)
    k=T.OnlineKnowledge()
    frame=zeros(UInt8,1,2)
    plans,paid=NamedTuple[],NamedTuple[]
    for (i,(cmd,n,total)) in enumerate(((1,2,2),(2,0,0),(1,0,0),(1,0,0)))
        before=string(i-1)
        command=(cmd,-1,-1)
        seal="s"*string(i)
        issued=(;proof=(;program=def,definition="d",question="q"),before,command,seal,
            edits=[NTuple{2,Int}[],[(j,1) for j in 1:n]],
            plan=T.portfolio_plan(def,[0,0],[Int(j<=n) for j in 1:2]))
        decision_record=Dict("capability"=>issued)
        plan=T.freeze_generated_methods(k,frame,before,command,i;decision_record,version)
        @test T.check_method_permission(k.dependencies,plan,before,command)
        push!(plans,plan)
        if i==3 && version>=5
            forged=deepcopy(plan)
            forged.challenges[1].members[1]=2
            @test_throws ErrorException T.check_method_permission(k.dependencies,forged,before,command)
            revoked=deepcopy(k.dependencies)
            T.invalidate_dependents!(revoked,[plan.challenges[1].id])
            @test_throws ErrorException T.check_method_permission(revoked,plan,before,command)
        end
        event=string(i)
        status=!settled && i==3 ? "open" : "settled"
        capability=(;event,before,seal,definition="d",status,values=(;totals=[total,0,0]))
        out=T.settle_generated_methods!(k,plan,frame,frame,event,i==3 ? third : event;decision_record,capability)
        push!(paid,out)
    end
    @test T.verify_revision_tasks(k)
    plans,paid
end

@testset "先查计数必要界，再核旧投影与替代答复" begin
    N.with_backend(N.contract()) do
        def=T.finite_synthesis(T.portfolio_interface(),examples;work=80).program
        @test T.revision_version(T.revision_history(T.OnlineKnowledge()))==4
        plans,paid=trial(def)
        @test isempty(plans[3].calls) && isempty(paid[3].uses)
        @test only(plans[3].challenges).answer.kind===:forced
        @test only(paid[3].challenges).status===:refuted && only(paid[3].challenges).replacement===:supported
        @test only(paid[3].repairs).ports==[1,3]
        @test only(paid[4].uses).id==only(paid[3].repairs).id
        @test only(paid[4].uses).status===:supported
        for (_,q) in (trial(def;third="2"),trial(def;settled=false))
            @test only(q[3].challenges).status===:unknown && isempty(q[3].repairs) && isempty(q[3].withdrawn)
        end
        previous,q=trial(def;version=4)
        @test only(previous[3].calls).expected==2 && !haskey(q[3],:challenges)
        item=(;ports=[1],rows=[[10,1,1,6],[10,5,2,6]],target=[5,1])
        other=T.revision_replacement(item,[10,1,2,6],0,2)
        @test other.kind===:projection && other.ports==[2] && other.expected==1
        @test T.revision_replacement(item,[10,1,0,6],0,2).kind===:open
        both=(;ports=[1],rows=[[10,1,1,1],[10,5,2,2],[10,4,3,3]],target=[5,1,2])
        @test T.revision_replacement(both,[10,1,2,3],0,2).candidates==[1,2]
        f=T.revision_fibres((;proof=(;program=def),plan=T.portfolio_plan(def,[1,0],[0,0])))
        @test T.revision_interval(f,[1,2])==(0,1)
        @test T.revision_interval(f,[1,2,3])==(1,2)
        proof=(;program=def)
        issued=(;proof,plan=T.portfolio_plan(def,[1,0],[0,0]))
        candidate=(;id="c",purpose=:aggregate,members=[1,2],expected=1)
        joint=T.screen_revisions([candidate],issued,nothing,nothing)
        @test isempty(joint.calls) && length(joint.challenges)==2
        @test all(x->x.reason===:joint && x.lower==0 && x.upper==1 &&
              x.subset==[1,2] && x.proposals==[1,1] && x.answer.kind===:open,joint.challenges)
        @test_throws ErrorException T.screen_revisions([candidate,candidate],issued,nothing,nothing)
        @test isempty(T.screen_revisions([merge(candidate,(;expected=0))],issued,nothing,nothing).challenges)
    end
end
end

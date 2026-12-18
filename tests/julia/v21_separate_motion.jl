using Test,TddESCat

@testset "角色间距改变后只核验有双端独立依据的位移" begin
    T=TddESCat
    action=Dict("id"=>1)
    function sample(id,y;dx=0,dy=0,parent="pre")
        local frame=zeros(UInt8,20,20)
        frame[3+dy:4+dy,3+dx:4+dx].=3
        frame[y+dy:y+1+dy,4+dx:5+dx].=6
        return (event=Dict("event_id"=>id,"before_ref"=>parent),
            observation=T.PublicObservation("g","s",[frame],"NOT_FINISHED",0,1,action,[1,2],false))
    end
    pre=sample("pre",12)
    source=sample("source",12;dx=3)
    record=T.observed_effects(pre,source)
    before=last(pre.observation.frames)
    rule=T.observed_joint_model(record,before,last(source.observation.frames))
    @test length(rule.effects)==2 && all(m->m.family==:translation,rule.effects)
    guard=T.GuardSearch(T.MotionPredicate[],["source"],String[],String[],true,true,1)
    model=T.ActiveMechanism(rule,guard,String[],String[])
    current=sample("later",9)
    frame=last(current.observation.frames)
    groups=T.public_components(frame)
    selected=T.candidate_evaluation(model,frame,groups,T.enclosure_pairs(groups),action,Int[];relative_transfer=true)
    @test selected.reason=="joint_role_placement" && selected.truth==T.disproven
    function forecast(f=frame;origin=record,cmd=action)
        T.frozen_effect_queries(model,selected,f,Int[],"ctx",Dict();source="later",
            transients=nothing,origin,source_frame=before,action=cmd)
    end
    @test isempty(forecast(;origin=nothing))
    @test isempty(forecast(;cmd=Dict("id"=>2)))
    claims=forecast()
    @test length(claims)==4 && all(T.independent_effect_port,claims)
    @test Set(q.port for q in claims)==Set([1,2])
    group=(choice=(;model=rule,selected.fragments),claims,qualification=selected.reason)
    after=sample("after",9;dx=3,parent="later")
    next=last(after.observation.frames)
    result=T.observed_effects(current,after)
    checks=T.settle_effect_queries!(T.OnlineKnowledge(),[group],next,result,T.public_components(next);learn=false)
    @test length(checks)==4 && all(r->r.independent && r.status==:supported && r.joint_status==:unresolved,checks)
    rival=copy(frame)
    rival[17:18,3:4].=3
    @test length(forecast(rival))==2
    changed=copy(frame)
    changed[3:4,6:7].=8
    @test length(forecast(changed))==2
    a,b=selected.fragments
    overlap=[a,merge(b,(;expected=a.value.-b.value))]
    @test !any(T.separated_motion_ports(rule,overlap,frame,record,action))
end

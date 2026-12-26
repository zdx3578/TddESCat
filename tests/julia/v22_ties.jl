module TiedTests
using Random, TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function probes(rng,i,mode,trial)
    base=mode==1 ? (;action=Dict("id"=>i),reason="sample_action_alternative") :
        (;action=T.click_action((i,1)),reason="probe_visible_object")
    p=(;base...,question="q$i",source=:intervention,control=i>1 && rand(rng,1:10)==1)
    if mode==1
        roles=[(;box=(x,2,4,5),visited=i==1 || rand(rng,Bool)) for x in 1:3]
        rand(rng,Bool) && i>1 && pop!(roles)
        return merge(p,(;motion_probe=shuffle!(rng,roles)))
    end
    if mode==2
        probe=i==1 ? (;role="repeat",source="first") :
            (;role="contrast",source=rand(rng,("first","second")),peer=(rand(rng,1:6),1))
        p=merge(p,(;form_probe=probe))
    end
    test=(;origin=rand(rng,1:2),sources=[2,3],span=rand(rng,-2:4))
    return merge(p,(;placement_probe=test))
end

function review()
    w=N.CHANNEL[]
    rng=MersenneTwister(3722)
    @testset "同分命令的可达落点、匹配对象和位移" begin
        winners=Set{Symbol}()
        for mode in 1:3, trial in 1:60
            candidates=[probes(rng,i,mode,trial) for i in 1:5]
            keys=[T.action_key(p.action) for p in candidates]
            leaders=Dict(zip(keys,candidates))
            for allow in (true,false)
                baseline=T.frozen_probes(leaders,keys,allow)
                revised=T.native_probes(w,leaders,keys,allow)
                @test isequal(baseline,revised)
                for (k,v) in pairs(revised)
                    isnothing(v) || push!(winners,k)
                end
            end
        end
        @test winners==Set([:form,:placement,:motion])
    end
    @testset "保留全体后继的合法义务，同票且完整时才接管" begin
        adopted=(;scope="goal",grant="permission",mode=:adopt)
        offers=[(;question="q$i",control=true,action=Dict("id"=>i),control_use=adopted) for i in 1:3]
        ready=Set(p.question for p in offers)
        order=[2,1,3]
        changed=0
        for trial in 1:180
            domain=(;goal_ref="g",projection="proof")
            views=[(;id=i,actions=[j for j in 1:3 if rand(rng,Bool)]) for i in 1:6]
            rows=map(1:3) do i
                states=trial%2==0 ? [i] : [rand(rng,1:6) for _ in 1:4]
                g=(;domain,guaranteed=trial%7==0 ? nothing : 1,branches=[(;belief=states)])
                (;action=(i,-1,-1),goal=g,science=trial%11==0 ? :experimental : nothing)
            end
            counts=Dict(r.action=>1 for r in rows)
            leaders=Dict(r.action=>(;source=:public_goal,control=trial%5!=0,root_consequence=r.goal) for r in rows)
            requests=[Dict("goal"=>"g","requirements"=>[Dict("action"=>p.action,"question"=>p.question,
                "scope"=>"goal","grant"=>i==1 ? "denied" : "permission")],"id"=>i,"window"=>"test")
                for (i,p) in enumerate(offers)]
            inputs=(;remaining=trial%13==0 ? 1 : 3,preservation=requests,preservation_feedback_version=1+trial%2,
                planning_proofs=Dict("proof"=>(;projected_inputs=(;views))))
            args=(rows,order,counts,leaders,offers,ready,inputs)
            result=T.native_preservation(w,args...)
            @test isequal(result,T.preserving_root_choice(args...))
            changed+=Int(!isnothing(result) && result.winner!=result.baseline)
        end
        @test changed>0
    end
end
N.with_backend(review,N.contract())
end

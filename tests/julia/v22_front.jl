module NativeFrontTests
using TddESCat, Random, Test
const T=TddESCat
const N=T.NativeActionCategory

function offer(i,a,t)
    seed=(question="q$i",action=Dict("id"=>a),source=:base,unit=:public_coverage,control=false,
          ready=true,reason="ordinary",subject=())
    t==1 && return merge(seed,(source=:repeat_confirmation,))
    t==2 && return merge(seed,(control=true,))
    t==3 && return merge(seed,(control=true,control_use=(mode=:adopt,)))
    t==4 && return merge(seed,(policy_conflict_probe=true,))
    t==5 && return merge(seed,(control_recheck=true,))
    t==6 && return merge(seed,(common_probe=true,))
    t==7 && return merge(seed,(permutation_probe=true,))
    t==8 && return merge(seed,(endpoint_repetition=true,))
    t==9 && return merge(seed,(slot_probes=true,))
    t==10 && return merge(seed,(pulse_probe=(;),))
    t==11 && return merge(seed,(operator_probe=true,))
    t==12 && return merge(seed,(goal_continuation=true,))
    t==13 && return merge(seed,(visual_continuation=true,))
    t==14 && return merge(seed,(source=:relation,reason="probe_blocked_query",
                                subject=((reopened=[1],),)))
    t==15 && return merge(seed,(source=:spatial,reason="experiment_on_unknown_visual_effect",
                                subject=(nothing,1)))
    t==16 && return merge(seed,(source=:relation,reason="test_history_response",
        subject=(0,0,0,0,(history=(ticket="pending",continuation=false,window=2,
                    changed_action=false,answer="unknown"),))))
    t==17 && return merge(seed,(operational_probe=(priority=(1,0,0,0,i%3,2,-i%2),),))
    seed
end

function check(offers,pref,ready,settings)
    grouped=T.command_groups(offers)
    f=T.frozen_front(offers,pref,ready,offers,grouped,settings)
    g=T.native_front(N.CHANNEL[],offers,pref,ready,offers,grouped,settings)
    @test f.priority==g.priority
    @test [p for p in f.admissible if p.question in f.priority]==g.admissible
    @test (isnothing(f.recheck) ? nothing : f.recheck.purpose)==
          (isnothing(g.recheck) ? nothing : g.recheck.purpose)
    for k in (:operational_experiment,:common_experiment,:permutation_experiment,:slot_experiment,
              :pulse_experiment,:operator_experiment)
        @test f[k]==g[k]
    end
    return g
end

function review()
    @testset "已知复访和受保护义务" begin
        first=Set(["q1"]); ready=Set(["q1","q2"])
        flags=(;revisits=(resolved=[(1,-1,-1)],reproduced=[(1,-1,-1)]))
        for (kind,expected) in ((0,2),(1,1),(2,1),(3,1),(6,1),(7,1),(8,1),(12,1),(13,1),(16,2))
            pair=NamedTuple[offer(1,1,kind),offer(2,2,0)]
            got=check(pair,first,ready,flags)
            @test only(got.admissible)==pair[expected]
            @test only(check(pair[1:1],first,first,flags).admissible)==pair[1]
        end
        guide=merge(offer(1,6,0),(action=T.click_action((0,0)),source=:intervention,
            reason="probe_visible_object",pulse_probe=(same_command=true,transfer=true)))
        rival=merge(offer(2,6,0),(action=T.click_action((0,0)),source=:endpoint,
            reason="test_endpoint_transform",unit=:controlled_contrast))
        second=Set(["q2"])
        via=check([guide,rival],second,ready,(;))
        @test via.pulse_experiment && via.shared_guides[(6,0,0)]==["q1"]
    end
    @testset "复访、再提问与重开优先级" begin
        rng=MersenneTwister(227733)
        for trial in 1:400
            batch=NamedTuple[offer(i,rand(rng,1:5),rand(rng,0:17)) for i in 1:rand(rng,1:20)]
            ready=Set([batch[1].question])
            pref=copy(ready)
            for item in batch
                rand(rng,Bool) && push!(ready,item.question)
                item.question in ready && rand(rng,Bool) && push!(pref,item.question)
            end
            resolved=[(j,-1,-1) for j in 1:5 if rand(rng,Bool)]
            repeats=filter(_->rand(rng,Bool),resolved)
            policy=(;control_routing=rand(rng,Bool),branches=trial%7==0 ? ["q1"] : String[],
                history=trial%11==0 ? ["q2"] : String[],revisits=(;resolved,reproduced=repeats),
                operator_reopened=ready,permutation_experiments=rand(rng,Bool),
                slot_experiments=rand(rng,Bool),pulse_experiments=rand(rng,Bool),
                common_experiments=rand(rng,Bool),operational_experiments=rand(rng,Bool))
            check(batch,pref,ready,policy)
            coverage=trial%4==0 ? T.PublicActionKey[] : [(1,-1,-1)]
            rows=[(;question="r$(rand(rng,1:5))",action=T.action_key(p.action),
                required=rand(rng,1:4),admitted=rand(rng,Bool)) for p in batch]
            deadline=T.native_deadline(N.CHANNEL[],rows,coverage,4,trial)
            @test deadline==T.experiment_rotation(rows,coverage,4,trial)
        end
    end
end
N.with_backend(review,N.contract())
end

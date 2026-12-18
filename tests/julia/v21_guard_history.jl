using Test, TddESCat

@testset "条件读取只接受本关连续普通动作，缺读不能充当反例" begin
    T=TddESCat
    recent=T.RecentAction(2)
    suffix=T.HistorySuffix([2,3])
    count=T.ContrastGuard(:command_count,(0,0),2,2,1,true)
    transient=T.TransientColor(0x04)
    read(p,h)=T.evaluate_predicate(p,nothing,nothing,(0,0),h,nothing,Set([0x04]))
    @test read(recent,[0,2])==T.proven
    @test read(recent,[7,3])==T.disproven
    @test read(transient,[2])==T.proven
    for p in (recent,suffix,count,transient), h in (Int[],[0],[7],[2,7],[2,0])
        @test read(p,h)==T.unknown_truth
    end
    for p in (suffix,count)
        @test read(p,[7,2,3])==T.proven
        @test read(p,(0,2,3))==T.proven
        @test read(p,[7,3])==T.unknown_truth
        @test read(p,[0,3])==T.unknown_truth
        @test read(p,[1,3])==T.disproven
    end
    for p in (T.RecentAction(7),T.RecentAction(0),T.HistorySuffix([7,3]),T.HistorySuffix([0,3]),T.HistorySuffix(Int[]))
        @test read(p,[2,3])==T.unknown_truth
    end
    for before in ([7],[0],Int[])
        trial=T.search_guards(["p","n"],[1],[2],[recent],(atom,i)->read(atom,i==1 ? [2] : before))
        @test isempty(trial.excluded) && trial.unresolved==["n"] && !trial.feasible
    end
    frame=zeros(UInt8,6,6)
    frame[2,3]=4
    samples = [T.MotionExample(string(i),"origin",id,frame,frame,h,Set([0x04]))
               for (i,(id,h)) in enumerate(((1,[0,3]),(1,[7]),(7,[2,4]),(1,[0]),(0,[4])))]
    @test isempty(samples[3].previous_actions) && isempty(samples[5].previous_actions)
    @test samples[1].previous_actions==[3]
    @test isempty(samples[2].previous_actions) && isempty(samples[4].previous_actions)
    shape=T.ColorCell[(2,1,0x04)]
    for (id,raw,expected) in ((1,[1,2,7,3,3],[3,3]),(2,[3,0,2],[2]),(3,[2,7],Int[]),(7,[1,1],Int[]))
        ledger=copy(raw)
        sample=T.MotionExample("ev","pre",id,frame,frame,ledger)
        @test sample.previous_actions==expected && ledger==raw
        binding=T.MotionBinding(shape,T.anchor(shape))
        example=T.AssociationExample(sample,binding,T.proven)
        order=T.observed_orders(example,T.support_features(sample.before,binding)).time
        @test order.known==order.possible==string.(expected)
        @test order.definition.version==2
    end
    @test all(isnothing(s.previous_transients) for s in samples[2:end])
    pool=T.predicate_pool(samples,[(0,0,0x04)],(1,0);bindings=fill(nothing,length(samples)),history_lengths=(1,2))
    @test [p.id for p in pool.pool if p isa T.RecentAction]==[3]
    @test all(p->!(p isa T.HistorySuffix),pool.pool)
    function observation(id,level;guid="s",reset=false)
        obs=T.PublicObservation("g",guid,[frame],"NOT_FINISHED",level,3,Dict("id"=>id),[1,2,3,7],reset)
        return (;observation=obs)
    end
    history=[0,2]
    crossing=observation(3,1)
    T.append_command_history!(history,observation(2,0),crossing)
    @test isempty(history)
    @test read(count,history)==T.unknown_truth
    T.append_command_history!(history,crossing,observation(3,1))
    @test read(count,history)==T.unknown_truth
    T.append_command_history!(history,observation(3,1),observation(2,1))
    @test read(count,history)==T.proven
    T.append_command_history!(history,observation(2,1),observation(3,1;guid="other"))
    @test isempty(history)
    T.append_command_history!(history,observation(3,1),observation(0,1;reset=true))
    @test history==[0] && read(recent,history)==T.unknown_truth
    # New command is isolated even if its entire input suffix was ordinary.
    function forecast(id)
        action=Dict("id"=>id)
        role=T.ColorCell[(2,1,0x04)]
        effect=T.EffectModel(:count,role,nothing,[1,2],T.ColorCell[],false)
        rule=T.JointMechanism("example",id,[effect],["definition"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
        condition=T.GuardSearch(T.MotionPredicate[recent],["training"],String[],String[],true,true,1)
        model=T.ActiveMechanism(rule,condition,String[],String[])
        expression=(;code="0",ports=("source",),guard=(("visible",1),))
        image=(;expression,value=2,applicable=T.proven,reads=["input"])
        part=(;family=:count,basis=1,instance="visible",token_support=role,expected=2,images=[image])
        selected=(;fragments=[part],reason="published_joint_effects")
        return T.frozen_effect_queries(model,selected,frame,[2],"scene",Dict();
            source="input",action,retired=NamedTuple[],transients=nothing,version="version",digest="meaning")
    end
    @test length(forecast(1))==2
    isolated=forecast(7)
    @test length(isolated)==2 && all(q->isnothing(q.holds) && q.guard=="unknown_truth",isolated)
end

if haskey(ENV,"TDDE_BP35_PREFIX")
    @testset "BP35 相邻第七指令不能支撑 RecentAction、HistorySuffix 或计数" begin
        T=TddESCat
        store=T.RunStore(ENV["TDDE_BP35_PREFIX"])
        receipt(n)=T.experiment_entry(store,T.experiment_event(store,"e-5930c4120e399e57-"*T.command_id(n)))
        prior,left,right,following=receipt.(77:80)
        @test left.event["action"]==right.event["action"]==Dict("id"=>7)
        @test right.event["before_ref"]==left.event["event_id"]
        raw=[prior.event["action"]["id"],7]
        @test last(raw)==7
        sample=T.motion_example(left,right;history=raw)
        @test isempty(sample.previous_actions)
        @test isempty(T.motion_example(right,following;history=[4,7,7]).previous_actions)
        @test isnothing(sample.previous_transients)
        for p in (T.RecentAction(7),T.RecentAction(2),T.HistorySuffix([7,7]),T.ContrastGuard(:command_count,(0,0),2,2,1,true))
            read(h)=T.evaluate_predicate(p,nothing,nothing,nothing,h)
            @test read(raw)==T.unknown_truth
            @test read(sample.previous_actions)==T.unknown_truth
            @test read(T.motion_example(right,following;history=[7,7]).previous_actions)==T.unknown_truth
        end
        println("BP35 ",left.event["event_id"]," -> ",right.event["event_id"]," raw=",raw,
                " eligible=",sample.previous_actions," prior-7=unknown_truth")
    end
end

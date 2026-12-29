module ResponseAdmissionTests
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory

include(joinpath(@__DIR__,"../bench/v22_response_fixture.jl"))

@testset "click capacity and compulsory positions" begin
    frame=zeros(UInt8,4,4)
    d=T.public_click_domain(frame,2,[(0,0),(1,1),(2,2)],[(2,2)],[(3,3),(3,3),(0,0)])
    @test T.OnlineDriver.freeze_response_domain === T.freeze_response_domain
    @test d.selected==[(2,2),(3,3)] && d.dropped==[(0,0),(1,1)]
    @test d.introduced==[(3,3),(0,0)] && d.excess==0
    @test T.public_click_domain(frame,1,[(3,3)],[(2,2),(0,0)],[(1,2)]).excess==1
    @test_throws ArgumentError T.public_click_domain(frame,3,[(4,1)],[],[])
    @test_throws ArgumentError T.public_click_domain(frame,3,[(1,1)],[],[(1,-1)])
    obs=observation("root",nothing,frame,Dict("id"=>0),1).observation
    @test_throws ArgumentError T.public_action_candidates(obs,4;menu=[1],role_points=[(3,2)])
    listing=T.public_action_candidates(obs,3;menu=[6],required_points=[(1,0)],
        role_points=[(2,2),(3,1)],program_points=_->[(3,1)])
    @test Set(T.action_key.(listing.actions))==Set([(6,2,2),(6,1,0),(6,3,1)])
    @test listing.click_count==3
    @test_throws ErrorException T.ranked_public_actions(T.OnlineKnowledge(),obs,Int[],Dict(),3;
        role_points=[(3,1)],step_demand=true)
end

N.with_backend(N.contract()) do
    @testset "公开菜单与游标决定任务入口" begin
        D=T.OnlineDriver
        config=Dict("common_action_version"=>T.COMMON_ACTION_VERSION,"slot_probe_version"=>T.SLOT_PROBE_VERSION,
            "response_operator_version"=>T.RESPONSE_OPERATOR_VERSION,"primitive_probe_version"=>1,
            "operator_monitor_version"=>T.OPERATOR_MONITOR_VERSION,"information_route_version"=>1,
            "goal_batch_version"=>1,"family_audit_version"=>1)
        services=D.controller_inputs(false,1,D.cursor_inputs(nothing,nothing,nothing),nothing,
            config,Dict("circuit_query"=>1),1)
        @test keys(services)==D.CONTROLLER_INPUTS
        menus=([1,2],[6],[7],[6,7,5],[5,2,4,1,3,7],[7,2,6,5,4,1,3])
        for mask in 0:63, menu in menus, ready in (true,false)
            bits=ntuple(i->!iszero(mask & (1<<(i-1))),6)
            inputs=NamedTuple{D.CONTROLLER_INPUTS}((bits...,ntuple(i->ready,10)...))
            entry=D.public_tasks(menu,inputs)
            gate=entry.allow
            click=bits[2] && !bits[1] && 6 in menu
            open=!(bits[1] || any(bits[3:5]))
            plain=bits[2] && !bits[1] && !(6 in menu) && any(<=(5),menu) && ready
            @test gate==(;unlocked=open,objects=click,primitive=plain,common=ready,
                slots=click && ready,pulse=click && ready,monitor=click && ready,
                positions=open && !bits[6] && ready && 6 in menu,
                information=ready,circuit=ready,producer=ready,discovery=ready,families=ready)
            @test entry.proof.menu==collect(menu) && entry.proof.facts==inputs
        end
        for k in 7:16
            tasks=D.public_tasks([6],merge(services,NamedTuple{(D.CONTROLLER_INPUTS[k],)}((false,))))
            @test k in values(tasks.proof.blocked) || k==8
        end
        waiting=merge(services,(;continuation=true))
        @test D.public_tasks([6],waiting).proof.blocked.positions== -3
        @test D.public_tasks([6],services).allow.positions
        @test D.public_tasks([1],merge(services,(;primitive=false))).proof.blocked.primitive==8
        @test D.public_tasks([7],services).proof.blocked.primitive==18
        @test D.public_tasks([6],merge(services,(;confirmation=true))).proof.blocked.positions== -6
        @test_throws ErrorException Base.ScopedValues.with(()->D.public_tasks([1],services),N.CHANNEL=>nothing)
    end

    @testset "原始模型目录、已撤条件和共用资源先于证明扩展" begin
        # Same condition, two owners, a stale observed occurrence and
        # two incompatible redeclarations of an observation key.
        rows=[(6,31,31),(1,0,32),(6,0,31),(6,30,30),(6,0,31),(6,30,31)]
        @test T.public_sources(rows,0,false)==[-1,1,1,0,1,1]
        @test T.public_sources(rows[[1,2,4]],0,false)==[0,1,0]
        # A child arrives before the refuted ancestor. The second
        # condition has a different parent but binds the same movers.
        child=(1,5,1,1,0,0,0,42)
        rival=(2,6,1,1,0,0,0,42)
        parent=(5,0,-1,1,1,1,42,0)
        unproved=(6,0,0,1,3,0,0,0)
        shadow=(7,0,1,0,0,0,0,0)
        sources=[child,rival,parent,unproved,shadow]
        @test T.public_sources(sources,6,true)==[1,1,-3,-4,-1,0,-2]
        @test T.public_sources(sources,6,false)==[1,0,-3,1,-1,0,-2]
        @test T.public_sources(sources[[1,2,4,5]],6,true)==[0,0,1,1,0,-2]
        @test T.public_sources(reverse(sources),6,true)==[1,1,-2,0,-1,-4,-3]
        for id in 1:7, compose in (false,true), cause in 0:3, consumes in 0:1, anchor in (0,42,73)
            blocker=(5,0,-1,0,cause,consumes,anchor,0)
            block=compose && cause!=0 && consumes==1 && anchor!=0
            expected=[1,Int(block),cause==1 ? -3 : block && anchor==42 ? -4 : 1,
                block && anchor==42 ? -4 : 1,-1]
            matrix=[child,rival,blocker]
            @test T.public_sources(matrix,id,compose)==expected
            @test Base.ScopedValues.with(()->T.public_sources(matrix,id,compose),N.CHANNEL=>nothing)==expected
        end
        @test T.public_sources(NTuple{8,Int}[],4,true)==[0,0]
        @test_throws ErrorException T.public_proof_demand([(x=1,)],Bool[],1,false)
    end

    @testset "同令供应者逐一核对证明，重复图仅共享请求" begin
        ports(mask)=Dict(string(i)=>i for i in 0:3 if !iszero(mask & (1<<i)))
        pending=[(expected=ports(a),proofs=ports(b)) for a in 0:15 for b in 0:15]
        expected=Int[(a&b)==a for a in 0:15 for b in 0:15]
        @test T.public_proof_coverage(pending,6)==expected
        @test T.public_proof_coverage(reverse(pending),1)==reverse(expected)
        @test Base.ScopedValues.with(()->T.public_proof_coverage(pending,6),N.CHANNEL=>nothing)==expected
        @test T.public_proof_coverage([(expected=ports(0),proofs=ports(0))],7)==[1]
        @test isempty(T.public_proof_coverage(NamedTuple[],1))
        @test T.public_proof_coverage([(expected=ports(3),proofs=ports(1)),
            (expected=ports(3),proofs=ports(2))],3)==[0,0]
        cache=T.PublicSourceDiagram()
        requests=[(2,5,1,1,0,0,0,0),(5,0,-1,1,1,0,0,0)]
        seq=N.CHANNEL[].kernel.sequence
        @test T.public_demand_codes(requests,6,false,cache)==[1,0,-3,-1]
        @test T.public_demand_codes(copy(requests),6,false,cache)==[1,0,-3,-1]
        @test N.CHANNEL[].kernel.sequence==seq+1
        @test T.public_demand_codes(requests[1:1],6,false,cache)==[0,0,1]
        @test T.public_demand_codes(reverse(requests),6,false,cache)==[1,0,-1,-3]
        @test T.public_demand_codes(requests,6,true,cache)==[1,0,-3,-1]
        @test T.public_demand_codes(requests,2,true,cache)==[1,0,-3,-1]
        @test length(cache)==5
    end

    @testset "同一通道的冲突与总预测缺口并存，删源后重新选择" begin
        offer(id,pairs...)= (model=id,expected=Dict{String,Int}(pairs...))
        choices=[offer("late","y"=>3),offer("wide","x"=>1,"y"=>3),
            offer("early","y"=>3),offer("narrow","x"=>1)]
        positive=(channel="x",value=1,holds=true,semantics=:sufficient)
        negative=merge(positive,(;value=2))
        unknown=merge(positive,(;value=nothing,holds=nothing,semantics=:total))
        skip=merge(unknown,(;semantics=:sufficient))
        rejects=merge(positive,(;holds=false))
        other=merge(negative,(;holds=false))
        empty=merge(positive,(;value=nothing))
        signed=(positive,negative,unknown,skip,rejects,other,empty)
        function solve(claims,compose=false,rows=choices)
            forecasts=[(claims=(q,),) for q in claims]
            localcopy=copy(rows)
            reference=Base.ScopedValues.with(N.CHANNEL=>nothing) do
                T.public_support!(localcopy,forecasts,identity,compose,6)
            end
            original=copy(rows)
            decision=T.public_support!(original,forecasts,identity,compose,6)
            @test decision.chosen==reference.chosen && original==localcopy
            @test decision.covers==reference.covers
            disputes=T.disputed_control_channels(rows,forecasts)
            @test Set(k for (k,c) in decision.sections if c<=0)==disputes
            decision
        end
        for a in signed, b in signed, c in signed, compose in (true,false)
            answer=solve((a,b,c),compose)
            conflict=any(q->q in (negative,rejects,empty),(a,b,c))
            gap=unknown in (a,b,c)
            expected=conflict ? (gap ? -2 : -1) : gap ? 0 : 1
            @test sign(answer.sections["x"])==sign(expected)
            expected<0 && @test answer.sections["x"]==expected
        end
        for perm in ((unknown,negative,positive),(negative,positive,unknown),(positive,unknown,negative))
            disputed=solve(perm)
            @test disputed.sections["x"]==-2 && disputed.chosen.model=="early"
            @test isnothing(solve(perm,true).chosen)
        end
        @test solve((negative,positive)).sections["x"]==-1
        @test solve((unknown,positive)).sections["x"]==0
        @test solve((positive,)).chosen.model=="wide"
        @test solve((skip,other)).chosen.model=="wide"
        @test solve((positive,),false,[choices;offer("different","x"=>4)]).chosen.model=="early"
        @test solve((positive,),true,[choices;offer("different","x"=>4)]).chosen===nothing
        @test solve((positive,),false,[offer("single","y"=>3)]).chosen.model=="single"
        @test isnothing(solve((positive,),false,empty!(copy(choices))).chosen)
    end

    @testset "同源重复事实在发送前折叠，异源、反证、缺口与撤证保持独立" begin
        claim(value,holds,semantics=:sufficient;channel="x",proof=1)=(;channel,value,holds,semantics,proof)
        a=claim(1,true)
        same=claim(1,true,:total;proof=2)
        other=claim(2,true)
        negative=claim(1,false)
        missing=claim(nothing,nothing,:total)
        gap=claim(nothing,nothing)
        outside=claim(1,true;channel="absent")
        held=[a,same,other,negative,gap,missing,outside]
        raw=[(;claims=repeat(held,64)),(;claims=[a,same])]
        saved=deepcopy(raw)
        coded=T.public_support_relations(raw,Dict("x"=>1),identity)
        @test coded==[(1,1,1,1,0),(1,1,2,1,0),(1,1,1,0,0),(1,1,0,-1,0),(1,1,0,-1,1),(2,1,1,1,0)]
        @test raw==saved
        choices=[(;model="two",expected=Dict("x"=>1)),(;model="one",expected=Dict("x"=>1))]
        function check_group(groups,compose,section)
            frozen=deepcopy(groups)
            reference=copy(choices)
            baseline=Base.ScopedValues.with(N.CHANNEL=>nothing) do
                T.public_support!(reference,groups,identity,compose,6)
            end
            tested=copy(choices)
            trace=T.ExecutionTrace("","offline",ReentrantLock(),"","",0,0,Dict(),Dict())
            before=N.CHANNEL[].kernel.sequence
            result=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                T.public_support!(tested,groups,identity,compose,6)
            end
            @test N.CHANNEL[].kernel.sequence==before+1
            @test result.sections==Dict("x"=>section)
            @test result.chosen==baseline.chosen && result.covers==baseline.covers
            @test tested==reference && groups==frozen
            trace.counters
        end
        for compose in (true,false)
            count=check_group(raw,compose,-2)
            @test count["public_support_declarations"]==count["public_support_bodies"]==450
            @test count["public_support_channel_rows"]==386
            @test count["public_support_relations"]==6
            for (columns,answer) in (([a,same,gap],1),([a,other],-1),([a,negative],-1),
                                     ([a,missing],0),([a,negative,missing],-2),([outside],1))
                check_group([(;claims=repeat(columns,13))],compose,answer)
            end
            # Removing a last incompatible witness, or adding it back, is a
            # new request. No earlier reduction can decide that request.
            check_group([(;claims=[a,same,other])],compose,-1)
            check_group([(;claims=[a,same])],compose,1)
            check_group([(;claims=[a,same,other])],compose,-1)
        end
    end

    @testset "GAP 从逐命令证据计算优先级、诊断和稳定补入次序" begin
        op=A.action_number("public_domain")
        kernel=N.CHANNEL[].kernel
        for history in (Int[],[6],[6,2],[3,6]), composing in (true,false)
            rows=NamedTuple[]
            for id in 1:7, visits in (0,1,3), rejected in (false,true),
                    choice in (:absent,:experiment,:ordinary,:selection,:follow,:both)
                composing && choice in (:follow,:both) && continue
                family=choice in (:selection,:both) ? :selection : :motion
                chosen=choice in (:absent,:experiment) ? nothing : (fragments=[(;family)],)
                follow=choice in (:follow,:both) ? (read="condition",) : nothing
                experiment=choice==:experiment ? (witness=true,) : nothing
                action=Dict("id"=>id)
                id==6 && (action["x"]=mod(length(rows),8);action["y"]=div(length(rows),8))
                push!(rows,(;action,rejected,chosen,follow,experiment,reason="evidence",rank=(0,visits),
                    occurrence=length(rows)+1))
            end
            reference=Base.ScopedValues.with(N.CHANNEL=>nothing) do
                T.rank_public!(copy(rows),history,composing)
            end
            calls=kernel.traffic[op][1]
            native=T.rank_public!(copy(rows),history,composing)
            @test kernel.traffic[op][1]==calls+1
            @test native==reference
            @test issorted(getproperty.(native,:rank))
            @test sort!(getproperty.(native,:occurrence))==collect(eachindex(rows))
            # Evaluate an extra command, then insert it among earlier
            # verdicts. No authority may pass between tied source rows.
            row=only(T.rank_public!([rows[end]],history,composing))
            @test row==only(filter(r->r.occurrence==length(rows),reference))
            amended=[reverse(native);row]
            @test T.rank_public!(copy(amended))==sort(amended;by=r->r.rank,alg=Base.Sort.MergeSort)
            @test kernel.traffic[op][1]==calls+3
        end
        @test isempty(T.rank_public!(NamedTuple[],Int[],false))
    end

    @testset "unranked public frames, overlap, overflow and permission" begin
        frames=Matrix{UInt8}[zeros(UInt8,1,1), UInt8[1 0 1; 0 1 0],
            UInt8[0 1 2 0 1 3; 1 1 0 0 0 1; 1 1 1 0 1 0],
            UInt8[1 1 1 4 4 4 4;1 3 1 4 3 3 4;1 1 1 4 4 4 4]]
        ring=ones(UInt8,13,17)
        ring[3:end-2,3:end-2].=2
        ring[5:end-4,5:end-4].=3
        push!(frames,ring)
        push!(frames,permutedims(ring))
        for n in 1:17
            push!(frames,[UInt8(mod(x*x+y*n+x*y+div(y,n),2+mod(n,4))) for y in 1:n, x in 1:19])
        end
        for frame in frames
            h,w=size(frame)
            obs=(;frames=[frame],available_actions=[7,4,6,5,3,2,1])
            for probe in (true,false), limit in (0,1,4,512)
                options=(;object_probes=probe,required_points=[(w-1,0),(w-1,0)],
                    program_points=_->[(0,0),(0,h-1)],role_points=[(w-1,0),(w-1,h-1),(w-1,h-1)])
                reference=Base.ScopedValues.with(N.CHANNEL=>nothing) do
                    T.public_action_candidates(obs,limit;options...)
                end
                real=T.public_action_candidates(obs,limit;options...)
                @test real==reference
                @test real.click_domain.excess==max(0,length(reference.click_domain.protected)-limit)
            end
            basic=T.public_action_candidates(obs,1;menu=[6])
            @test length(basic.actions)==1
            @test isempty(basic.click_domain.protected)
            menu=[7,1,5]
            noxy=T.public_action_candidates(obs,0;menu,program_points=_->error("unasked programme"))
            @test getindex.(noxy.actions,"id")==menu && isnothing(noxy.click_domain)
            @test_throws ArgumentError T.public_action_candidates(obs,1;role_points=[(w,0)])
            @test_throws ArgumentError T.public_action_candidates(obs,1;program_points=_->[(0,h)])
            @test_throws ArgumentError T.public_action_candidates(obs,1;menu=[7,7])
        end
    end
    @testset "same-prefix refresh, role preimage, full rank and protected step" begin
        k=T.OnlineKnowledge()
        m=A.Memory(solve=N.solve)
        initial=fill(UInt8(9),6,7)
        initial[2:3,3].=1
        after=copy(initial);after[2:3,3].=0
        start=observation("s",nothing,initial,Dict("id"=>0),1)
        change=observation("a","s",after,Dict("id"=>6,"x"=>3,"y"=>1),2)
        record!(k,start,change)
        root=observation("t",nothing,initial,Dict("id"=>0),3)
        held=observation("b","t",initial,Dict("id"=>6,"x"=>4,"y"=>1),4)
        record!(k,root,held)
        shifted=observation("u",nothing,circshift(initial,(1,1)),Dict("id"=>0),5)
        prefix=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        @test prefix.stamp.settled==2 && (4,2) in prefix.points
        @test all(x->x.basis==:translated,prefix.plan.offers)
        before=deepcopy(m.quotient.responses.counters)
        decision=T.ranked_public_actions(k,shifted.observation,[0],Dict{T.PublicActionKey,Int}(),1;
            role_points=prefix.points)
        @test decision.click_count==1 && length(decision.ranked)==5
        @test (6,4,2) in T.action_key.(getproperty.(decision.ranked,:action))
        @test !isempty(decision.click_domain.dropped)
        assigned=T.admit_response_roles(prefix,m,k,shifted,decision,1)
        @test length(assigned.allowed)==1
        @test length(assigned.report.programs)==1
        @test length(assigned.report.offers)==2
        @test assigned.report.offers[1].supplier!=assigned.report.offers[2].supplier
        @test assigned.report.offers[1].question==assigned.report.offers[2].question
        @test T.verify_response_prefix(prefix,m,k,shifted,false)
        report=T.freeze_response_domain(assigned,decision.ranked)
        @test isempty(report.supplements)
        added=[(;action=Dict("id"=>6,"x"=>4,"y"=>3))]
        supplement=T.freeze_response_domain(assigned,vcat(decision.ranked,added))
        @test supplement.supplements==[(6,4,3)]
        @test !last(supplement.offers).admitted
        if !isempty(ARGS)
            pack(t)=(;before=t.sample.before_id,event=t.sample.event_id,command=T.action_key(t.action),
                 prior=collect.(eachrow(t.sample.before)),after=collect.(eachrow(t.sample.after)))
            T.atomic_json(only(ARGS),(;report,history=pack.(k.trials),
                frame=collect.(eachrow(last(shifted.observation.frames))),
                candidates=[(;row.action) for row in decision.ranked]))
        end
        @test_throws ErrorException T.verify_response_prefix(prefix,m,k,shifted,true)
        @test_throws ErrorException T.verify_response_prefix(prefix,m,k,start,false)
        changed=observation("u",nothing,initial,Dict("id"=>0),5)
        @test_throws ErrorException T.verify_response_prefix(prefix,m,k,changed,false)
        locked=T.prepare_response_prefix!(m,k,shifted,Dict();locked=true)
        @test isempty(locked.points) && isempty(locked.plan.offers)
        @test before==m.quotient.responses.counters
        @test_throws ErrorException T.verify_response_prefix(locked,m,k,shifted,false)
        push!(k.dependencies.invalid,"read-b")
        new=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        @test isempty(new.points) && new.stamp.settled==1
        @test_throws ErrorException T.verify_response_prefix(prefix,m,k,shifted,false)
    end
    @testset "换位的实测响应进入目标原像，撤回后从真实前缀重建" begin
        k=T.OnlineKnowledge()
        m=A.Memory(solve=N.solve)
        source=fill(UInt8(9),4,8)
        source[2,1:2]=[4,2]
        dest=circshift(source,(0,4))
        both=copy(source); both[2,5:6]=[4,2]
        changed=copy(source); changed[2,1:2]=[7,8]
        partial=copy(dest); partial[2,5]=7
        for (i,(before,act,after)) in enumerate(((source,5,changed),(source,2,source),
                                                (both,2,both),(dest,5,partial),(dest,2,dest)))
            start=observation("p$i",nothing,before,Dict("id"=>0),2i-1)
            result=observation("e$i","p$i",after,Dict("id"=>act),2i)
            record!(k,start,result)
        end
        shifted=observation("u",nothing,dest,Dict("id"=>0),11)
        prefix=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        actions=T.public_action_candidates(shifted.observation,1;role_points=prefix.points)
        decision=(;ranked=[(;action) for action in actions.actions],actions.click_domain)
        accepted=T.admit_response_roles(prefix,m,k,shifted,decision,1)
        report=T.freeze_response_domain(accepted,decision.ranked)
        @test report.translation_review==1
        @test prefix.plan.projection.translations==(matched=3,retained=0,covered=1,accepted=2,ambiguous=1,frames=2)
        @test only(report.programs).origins==[(0,1)]
        @test only(report.programs).exposure==(4,1)
        @test only(report.programs).atoms==[("e1",(0,1)),("e2",(0,1)),("e3",(0,1)),
                                           ("e4",(4,1)),("e5",(4,1))]
        @test only(report.offers).basis===:translated
        @test only(accepted.allowed).offer.targets==[(4,1,4,7),(5,1,2,2)]
        if !isempty(ARGS)
            history=[(;before=t.sample.before_id,event=t.sample.event_id,command=T.action_key(t.action),
                      prior=collect.(eachrow(t.sample.before)),after=collect.(eachrow(t.sample.after))) for t in k.trials]
            T.atomic_json(only(ARGS)*".translated",(;report,history,frame=collect.(eachrow(dest)),
                                                  candidates=decision.ranked,projection=prefix.plan.projection))
        end
        push!(k.dependencies.invalid,"read-e4")
        replay=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        @test replay.stamp.settled==4
        @test replay.plan.projection.translations.accepted==1
        @test !any(x->x.targets==only(accepted.allowed).offer.targets,replay.plan.offers)
    end
    @testset "intermediate frames survive the public prefix and supplier binding" begin
        k=T.OnlineKnowledge()
        m=A.Memory(solve=N.solve)
        initial=fill(UInt8(9),6,7)
        initial[2:3,3].=1
        start=observation("s",nothing,initial,Dict("id"=>0),1)
        after=copy(initial);after[2:3,3].=0
        mid=copy(initial);mid[2:3,3].=3
        change=observation("a","s",after,Dict("id"=>6,"x"=>3,"y"=>1),2)
        pushfirst!(change.observation.frames,mid)
        record!(k,start,change)
        root=observation("t",nothing,initial,Dict("id"=>0),3)
        held=observation("b","t",initial,Dict("id"=>6,"x"=>4,"y"=>1),4)
        pushfirst!(held.observation.frames,mid)
        record!(k,root,held)
        shifted=observation("u",nothing,circshift(initial,(1,1)),Dict("id"=>0),5)
        prefix=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        actions=T.public_action_candidates(shifted.observation,1;role_points=prefix.points)
        decision=(;ranked=[(;action) for action in actions.actions],actions.click_domain)
        accepted=T.admit_response_roles(prefix,m,k,shifted,decision,1)
        report=T.freeze_response_domain(accepted,decision.ranked)
        @test report.member_version==prefix.plan.projection.version==2
        @test report.census["multi_window"]==2 && report.census["restored"]==2
        @test only(only(report.programs).membership)==(origin=(2,1),sources=[
            (purpose="endpoint",rows=[1]),(purpose="participation",rows=[1,2]),(purpose="process",rows=[1,2])])
        @test all(e->e[3:4]==(1,0),only(accepted.allowed).offer.targets)
        if !isempty(ARGS)
            history=[(;before=s.event["event_id"],event=r.event["event_id"],command=T.action_key(r.observation.action),
                    prior=collect.(eachrow(last(s.observation.frames))),after=collect.(eachrow(last(r.observation.frames))),
                    frames=[collect.(eachrow(f)) for f in r.observation.frames]) for (s,r) in ((start,change),(root,held))]
            T.atomic_json(only(ARGS)*".phases",(;report,history,frame=collect.(eachrow(last(shifted.observation.frames))),
                candidates=decision.ranked))
        end
        push!(k.dependencies.invalid,"read-a")
        next=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        @test isempty(next.plan.offers) && next.stamp.settled==1
        @test !isempty(A.observed_bindings(m.quotient.responses;purposes=(:process,)))
        @test isempty(A.observed_bindings(m.quotient.responses;purposes=(:endpoint,)))
    end
end
end

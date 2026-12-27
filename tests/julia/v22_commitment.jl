module CommitmentTests
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../bench/v22_response_fixture.jl"))

function decide(service,base,allowed)
    T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,continuing_contact=false,
        conditional=false,object_probes=false,service,action_comparison=true,action_tradeoffs=true,
        compatible_service_votes=true,coverage_service=true,protect_opportunities=true,
        remaining_actions=7,experiment_deadline_version=1,source_routes=true,scope_rotation_version=1,
        spatial_start_version=1,operational_offers=allowed,science_scope=(;before_ref="u"))
end

function expired_before_post(directory,k,entry,ar,adjacent,service)
    # Exercise the real last pre-POST gate. No server is opened for this test.
    store=T.RunStore(directory)
    client=T.PublicClient(Dict{String,Any}(),T.HTTP.Client(;cookiejar=T.HTTP.CookieJar(),
        transport=T.HTTP.Transport()),nothing)
    rec=T.Recorder(store,client,6,4,nothing,2,25,"card",entry.observation,"u",false,
        ReentrantLock(),Dict("s"=>1,"a"=>2,"t"=>3,"b"=>4,"u"=>5),["s","a","t","b","u"])
    action=ar.choice.action
    state=(;knowledge=k,service)
    id=T.command_id(rec.next_sequence)
    record=Dict{String,Any}("command_id"=>id,"before_ref"=>"u","action"=>action,
        "adjacent_effect"=>adjacent,"task_arbitration"=>(;ar.choice,ar.served),
        "question_contracts"=>ar.contracts,"adopted_proofs"=>[])
    sha=T.write_public_decision(store,id*".json",record)
    ticket=(;before="u",decision_record=record,decision_sha256=sha,item=(;action),arbitration=ar,
        dispatch_scope=(;before="u",command=T.action_key(action),remaining=23,grants=()))
    issue=()->T.dispatch_cognitive_action!(rec,entry,state,ticket,nothing,(;execution=Dict()),nothing,nothing;
        frozen=false,commit=()->error("premature settlement"))
    @test isempty(T.unsent_revisions(rec))
    first=issue()
    @test first.withdrawal.decision==sha && !first.withdrawal.sent
    @test first.withdrawal.cause["reason"]=="response_sources"
    @test first.withdrawal.cause["excluded"]==["read-b"]
    @test first.withdrawal.cause["current"]!=first.withdrawal.cause["previous"]
    @test only(T.unsent_revisions(rec))["decision"]==sha
    @test T.read_blob(store,sha)==read(T.store_path(store,"decisions",id*".json"))
    @test (rec.next_sequence,rec.sent_count,rec.ordinary_sent,rec.before_ref)==(6,4,2,"u")
    @test all(d->isempty(T.records(store,d)),("commands","predictions","events","checks"))
    @test isempty(service.receipts) && isempty(service.pending)
    @test_throws ErrorException issue()
    rec.frozen=true
    @test_throws ErrorException issue()
    rec.frozen=false
    rec.before_ref="other"
    @test_throws ErrorException issue()
    rec.before_ref="u"
    replacement=merge(copy(record),Dict("unsent_revisions"=>T.unsent_revisions(rec)))
    digest=T.write_public_decision(store,id*".json",replacement)
    @test digest!=sha && only(T.unsent_revisions(rec))["decision"]==sha
    # A different ticket cannot introduce a second tombstone for the same change.
    ticket=merge(ticket,(;decision_record=replacement,decision_sha256=digest))
    @test_throws ErrorException issue()
    T.save_command(store,Dict("command_id"=>id,"completion"=>"sent"))
    @test_throws ErrorException issue()
    @test only(T.records(store,"commands"))["completion"]=="sent" && length(T.unsent_revisions(rec))==1
end

function exercise(worker)
    k=T.OnlineKnowledge()
    m=A.Memory(solve=N.solve)
    initial=fill(UInt8(9),6,8)
    initial[2:3,3].=1
    initial[2:3,5].=2
    after=copy(initial)
    after[2:3,3].=0
    after[2:3,5].=3
    start=observation("s",nothing,initial,Dict("id"=>0),1)
    change=observation("a","s",after,Dict("id"=>6,"x"=>3,"y"=>1),2)
    record!(k,start,change)
    root=observation("t",nothing,initial,Dict("id"=>0),3)
    held=observation("b","t",initial,Dict("id"=>6,"x"=>0,"y"=>0),4)
    record!(k,root,held)
    frame=circshift(initial,(1,1))
    entry=observation("u",nothing,frame,Dict("id"=>0),5)
    obs=entry.observation
    prefix=T.prepare_response_prefix!(m,k,entry,Dict();locked=false)
    visible=T.public_action_candidates(obs,1;role_points=prefix.points)
    ranked=[(;action,rank=(0,),reason="uncovered",follow=nothing,experiment=nothing,chosen=nothing)
            for action in visible.actions]
    admission=T.admit_response_roles(prefix,m,k,entry,(;ranked,visible.click_domain),1)
    allowed=admission.allowed
    @test length(allowed)==3 && unique(c.row.command for c in allowed)==[(6,4,2)]
    @test sort([length(c.offer.targets) for c in allowed])==[2,2,4]
    proposal=T.adjacent_selection(m,k,entry,ranked;locked=false,prefix)
    s=T.ServiceRound()
    choose=(item,options)->decide(s,item,options)
    function resolve(drop)
        function predict(ar,live,local_offer)
            trial=T.preview_operational(m,k,entry,ar,live,local_offer,nothing)
            (drop===:none || isempty(trial.claims) || length(live)!=length(allowed)) && return trial
            p=trial.adjacent.forecast
            # Fault injected after the complete postprocessor chain.
            edits=filter(e->first(e)!=0 || !(drop===:all || e[2]==3),p.edits)
            forecast=merge(p,(;edits,predicted=count(e->first(e)==0,edits)))
            merge(trial,(;adjacent=merge(trial.adjacent,(;forecast))))
        end
        T.resolve_response_round(choose,predict,first(ranked),proposal,allowed,()->error("illegal base retry"))
    end
    complete=resolve(:none)
    @test length(complete.claims)==3 && isempty(complete.attempts)
    @test length(complete.preview.generation.operational.extra)==4
    @test complete.preview.forecast.proven==0
    ablated=complete.preview.generation.operational.without
    @test complete.preview.generation.operational.version==2
    @test ablated.forecast.command==complete.preview.forecast.command
    @test isempty(ablated.forecast.edits)
    other=T.adjacent_commitment(m,entry,complete.ar.choice.action,proposal,:operational;archive=k)
    @test ablated.forecast==other.forecast && ablated.ordered==other.generation.ordered
    @test !haskey(other.generation,:operational)
    @test isempty(s.receipts) && isempty(s.pending)
    revoked=resolve(:first)
    @test length(revoked.attempts)==1 && length(only(revoked.attempts).failures)==2
    failed=only(revoked.attempts)
    rerun(live,removed=Set{String}())=T.final_response_decision(live,failed.claims,
        failed.endpoint,failed.blocked,removed,false,false)
    verdict=rerun(allowed)
    survivors=verdict.active
    @test !verdict.committed && !verdict.restore && only(survivors).row.supplier==only(revoked.claims).supplier
    @test verdict.failures==failed.failures
    @test_throws ErrorException rerun(allowed,Set([first(failed.failures).supplier]))
    @test_throws ErrorException rerun(survivors)
    targets=[(1,2,3,4)]
    rival=(;kind=:adjacent,supplier="adjacent",question="local",targets,target=T.semantic_hash(targets))
    local_decision(base,used)=T.final_response_decision(allowed,[rival],A.Edit[],Set(),Set{String}(),base,used)
    retry=local_decision(true,false)
    @test retry.active==allowed && retry.restore && !retry.committed
    @test_throws ErrorException local_decision(false,false)
    @test_throws ErrorException local_decision(true,true)
    @test_throws ErrorException rerun([allowed;first(allowed)])
    changed=copy(failed.claims)
    changed[1]=merge(first(changed),(;question="wrong"))
    @test_throws ErrorException T.final_response_decision(allowed,changed,failed.endpoint,
        failed.blocked,Set{String}(),false,false)
    @test length(revoked.claims)==1 && revoked.ar.choice.action==complete.ar.choice.action
    @test length(revoked.ar.served)==1
    @test only(revoked.claims).targets==[(5,2,2,3),(5,3,2,3)]
    @test all(r->all(m->m.reason===:omitted,r.missing),only(revoked.attempts).failures)
    @test isempty(s.receipts) && isempty(s.pending)
    lost=resolve(:all)
    @test isempty(lost.claims) && length(only(lost.attempts).failures)==3
    @test lost.ar.choice.source===:base && lost.ar.choice.action==first(ranked).action
    @test !any(x->x.source===:operational,lost.ar.candidates)
    @test_throws ErrorException T.resolve_response_round((a,b)->nothing,nothing,first(ranked),proposal,allowed,nothing)
    claim=only(revoked.claims)
    fallback=T.adjacent_commitment(m,entry,lost.ar.choice.action,lost.proposal,:base;archive=k)
    fallback=T.freeze_response_commitment(m,k,prefix,lost,fallback)
    @test isempty(fallback.operational.claims) && fallback.operational.scope.events==["a","b"]
    @test isempty(T.obligation_failures(worker,[claim],revoked.preview.forecast,Set{T.Pixel}()))
    f=T.obligation_failures(worker,[claim],revoked.preview.forecast,Set([(5,2)]))
    @test only(only(f).missing).reason===:protected
    altered=merge(revoked.preview.forecast,(edits=[(0,5,2,2,8),(0,5,3,2,3)],))
    @test only(only(T.obligation_failures(worker,[claim],altered,Set())).missing).reason===:overwritten
    actual=revoked.ar
    adjacent=T.freeze_response_commitment(m,k,prefix,revoked,revoked.preview)
    @test adjacent.operational.changed_by_supplier && adjacent.operational.primary==claim.supplier
    @test all(in(adjacent.reads),["a","b"])
    command=actual.choice.action
    contracts=T.freeze_question_contracts(actual,(;action=command),"u",(),nothing)
    @test only(contracts).operational_probe.supplier==claim.supplier
    ar=merge(actual,(;contracts))
    function check(x;at=obs,arb=ar)
        T.check_operational_permissions(k.dependencies,at,"u",command,Dict("adjacent_effect"=>x),
            arb;context=(;knowledge=k,entry))
    end
    @test isnothing(check(adjacent))
    @test only(T.scoped_services(contracts,())).roles==["service","experiment"]
    @test_throws ErrorException check(merge(adjacent,(;operational=merge(adjacent.operational,(;claims=NamedTuple[],attempts=NamedTuple[])))))
    @test_throws ErrorException check(merge(adjacent,(;forecast=altered)))
    @test_throws ErrorException check(merge(adjacent,(;operational=nothing)))
    @test_throws ErrorException check(adjacent;at=start.observation)
    @test_throws ErrorException check(adjacent;arb=merge(ar,(;contracts=NamedTuple[])))
    push!(k.dependencies.invalid,"read-b")
    @test_throws ErrorException check(adjacent)
    if length(ARGS)>1
        expired_before_post(ARGS[2],k,entry,ar,adjacent,s)
    else
        mktempdir(d->expired_before_post(d,k,entry,ar,adjacent,s))
    end
    delete!(k.dependencies.invalid,"read-b")
    @test isnothing(check(adjacent))
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(adjacent))))
    @test restored==adjacent && isnothing(check(restored))
    final=circshift(after,(1,1))
    result=observation("v","u",final,command,6)
    function grade(image)
        real=observation("v","u",image,command,6)
        T.adjacent_settlement(restored,entry,real,T.observed_effects(entry,real).pattern,
            T.receipt_query_boundary(obs,real.observation))
    end
    verdict=grade(final)
    @test only(verdict.operational).hit
    @test only(verdict.operational).primary && only(verdict.operational).changed
    multi=T.freeze_response_commitment(m,k,prefix,complete,complete.preview)
    concrete=(;before="u",event="v",command=T.action_key(command))
    for (image,boundary) in ((final,:continuous),(frame,:continuous),(final,:terminal))
        online=T.settle_operational(multi,concrete,[image],boundary)
        offline=Base.ScopedValues.with(N.CHANNEL=>nothing) do
            T.settle_operational(multi,concrete,[image],boundary)
        end
        @test online==offline && length(online)==3 && count(r->r.primary,online)==1
        @test all(r->isnothing(r.hit)==(boundary==:terminal),online)
    end
    @test !only(grade(frame).operational).hit
    effects=T.observed_effects(entry,result).pattern
    bound=T.adjacent_settlement(restored,entry,result,effects,(;history=:terminal))
    @test isnothing(only(bound.operational).hit)
    @test T.question_result(only(contracts),Dict(),(;operational=bound.operational);event="v")==
        (:pending,:operational_boundary)
    @test_throws ErrorException T.question_result(only(contracts),Dict(),(;verdict.operational);event="w")
    observations=(;verdict.operational)
    settled=T.settle_service!(s,ar,result.event;observations)
    @test only(settled.questions).reason===:operational_supported
    @test isempty(T.settle_service!(s,ar,result.event;observations).questions)
    @test length(s.receipts)==1
    changes=NamedTuple[]
    T.operational_learning!(changes,verdict.operational,"v")
    @test only(changes).consumer=="operational_observation"
    if !isempty(ARGS)
        pack(t)=(;before=t.sample.before_id,event=t.sample.event_id,command=T.action_key(t.action),
                 prior=collect.(eachrow(t.sample.before)),after=collect.(eachrow(t.sample.after)))
        report=T.freeze_response_domain(admission,ranked)
        candidates=[(;el.action) for el in ranked]
        arb=(;actual.choice,actual.candidates,actual.served,actual.source_replay)
        T.atomic_json(first(ARGS),(;report,candidates,history=pack.(k.trials),frame=collect.(eachrow(frame)),
            confirmed=collect.(eachrow(final)),arb,adjacent,contracts,verdict,settled))
    end
    # A contrary observation is trained only after the receipt. The same
    # history now contains an example contradicting the first binding.
    conflict=observation("c","s",initial,change.event["action"],7)
    record!(k,start,conflict)
    disputed=T.prepare_response_prefix!(m,k,entry,Dict();locked=false)
    @test isempty(disputed.plan.offers)
    @test_throws ErrorException check(adjacent)
    push!(k.dependencies.invalid,"read-c")
    repaired=T.prepare_response_prefix!(m,k,entry,Dict();locked=false)
    @test length(repaired.plan.offers)==length(prefix.plan.offers)
end

function mixed_obligation(worker)
    k=T.OnlineKnowledge()
    m=A.Memory(solve=N.solve)
    initial=fill(UInt8(9),6,7)
    initial[2:3,3].=1
    mid=copy(initial);mid[2:3,3].=3
    after=copy(initial);after[2,3]=0
    start=observation("s",nothing,initial,Dict("id"=>0),1)
    change=observation("a","s",after,Dict("id"=>6,"x"=>3,"y"=>1),2)
    pushfirst!(change.observation.frames,mid)
    record!(k,start,change)
    root=observation("t",nothing,initial,Dict("id"=>0),3)
    held=observation("b","t",initial,Dict("id"=>6,"x"=>4,"y"=>1),4)
    record!(k,root,held)
    frame=circshift(initial,(1,1))
    entry=observation("u",nothing,frame,Dict("id"=>0),5)
    obs=entry.observation
    prefix=T.prepare_response_prefix!(m,k,entry,Dict();locked=false)
    visible=T.public_action_candidates(obs,1;role_points=prefix.points)
    ranked=[(;action,rank=(0,),reason="uncovered",follow=nothing,experiment=nothing,chosen=nothing)
            for action in visible.actions]
    admission=T.admit_response_roles(prefix,m,k,entry,(;ranked,visible.click_domain),1)
    report=T.freeze_response_domain(admission,ranked)
    goals=[(3,2,1,0),(3,3,1,1)]
    @test only(admission.allowed).offer.targets==goals
    @test only(only(report.programs).membership).sources==[(purpose="participation",rows=[1])]
    proposal=T.adjacent_selection(m,k,entry,ranked;locked=false,prefix)
    service=T.ServiceRound()
    choose=(item,options)->decide(service,item,options)
    function resolve(corrupt)
        function predict(ar,live,local_offer)
            trial=T.preview_operational(m,k,entry,ar,live,local_offer,nothing)
            (!corrupt || isempty(trial.claims)) && return trial
            p=trial.adjacent.forecast
            edits=sort!(vcat(p.edits,[(0,3,3,1,4)]))
            forecast=merge(p,(;edits,predicted=count(e->first(e)==0,edits)))
            merge(trial,(;adjacent=merge(trial.adjacent,(;forecast))))
        end
        T.resolve_response_round(choose,predict,first(ranked),proposal,admission.allowed,()->error("illegal base retry"))
    end
    complete=resolve(false)
    @test isempty(complete.attempts) && only(complete.claims).targets==goals
    @test complete.preview.generation.operational.extra==goals[1:1]
    @test all(e->e[4]!=e[5],complete.preview.forecast.edits)
    @test isempty(T.obligation_failures(worker,complete.claims,complete.preview.forecast,Set()))
    @test only(only(T.obligation_failures(worker,complete.claims,
        complete.preview.forecast,Set([(3,3)]))).missing).reason===:protected
    revoked=resolve(true)
    @test isempty(revoked.claims) && revoked.ar.choice.source===:base
    miss=only(only(only(revoked.attempts).failures).missing)
    @test miss.reason===:overwritten && miss.target==last(goals) && miss.observed==(3,3,1,4)
    adjacent=T.freeze_response_commitment(m,k,prefix,complete,complete.preview)
    actual=complete.ar
    command=actual.choice.action
    contracts=T.freeze_question_contracts(actual,(;action=command),"u",(),nothing)
    ar=merge(actual,(;contracts))
    check(x)=T.check_operational_permissions(k.dependencies,obs,"u",command,
        Dict("adjacent_effect"=>x),ar;context=(;knowledge=k,entry))
    @test isnothing(check(adjacent))
    bad=merge(adjacent.forecast,(edits=vcat(adjacent.forecast.edits,[(0,3,3,1,4)]),))
    @test_throws ErrorException check(merge(adjacent,(forecast=bad,)))
    final=circshift(after,(1,1))
    result=observation("v","u",final,command,6)
    function grade(image)
        real=observation("v","u",image,command,6)
        T.adjacent_settlement(adjacent,entry,real,T.observed_effects(entry,real).pattern,
            T.receipt_query_boundary(obs,real.observation))
    end
    verdict=grade(final)
    @test only(verdict.operational).hit
    violated=copy(final);violated[4,4]=4
    @test !only(grade(violated).operational).hit
    @test !only(grade(frame).operational).hit
    settled=T.settle_service!(service,ar,result.event;observations=(;verdict.operational))
    @test only(settled.questions).reason===:operational_supported
    if !isempty(ARGS)
        history=[(;before=s.event["event_id"],event=r.event["event_id"],command=T.action_key(r.observation.action),
            prior=collect.(eachrow(last(s.observation.frames))),after=collect.(eachrow(last(r.observation.frames))),
            frames=[collect.(eachrow(f)) for f in r.observation.frames]) for (s,r) in ((start,change),(root,held))]
        candidates=[(;el.action) for el in ranked]
        arb=(;actual.choice,actual.candidates,actual.served,actual.source_replay)
        T.atomic_json(first(ARGS)*".mixed",(;report,candidates,history,frame=collect.(eachrow(frame)),
            confirmed=collect.(eachrow(final)),arb,adjacent,contracts,verdict,settled))
    end
end

N.with_backend(N.contract()) do
    @testset "完整组合、后置撤回、独立同令、签发及回执恢复" begin
        exercise(N.CHANNEL[].kernel)
    end
    @testset "局部变化和必要保持共享同一成员承诺" begin
        mixed_obligation(N.CHANNEL[].kernel)
    end
end
end

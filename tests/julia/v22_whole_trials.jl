module WholeTrialTests
using TddESCat, Test
const T=TddESCat
const R=T.RecursiveWholes
const D=T.GeneratedReads
const X=T.ExperimentSearch
const G=T.GeneratedRoutes
const N=T.NativeActionCategory
const command=(1,-1,-1)
const other=(2,-1,-1)
const a=[3,5,6,5,6]
const b=[3,0,6,5,6]
const before=zeros(UInt8,1,64)
function frames(masks)
    frame=copy(before)
    result=Matrix{UInt8}[]
    for k in 1:max(3,ndigits(maximum(masks);base=2))
        for (p,v) in pairs(masks)
            iszero(v&R.bit(k)) || (frame[p]⊻=UInt8(1))
        end
        push!(result,copy(frame))
    end
    result
end
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
function setup(masks=a)
    d=D.begin!(D.History(),"e0",before)
    D.advance!(d,T.AdjacentEffects.action_frame_diff("e1","e0",command,d.frame,frames(masks)))
    book=G.Memory()
    G.align!(book,d.anchor)
    book.last=d.before
    groups=Dict{String,Union{Nothing,String}}("e$i"=>"g$i" for i in 1:6)
    (;d,book,groups,k=T.OnlineKnowledge())
end
function probe(x;mode="full",rem=8,offer=nothing,commands=[command],groups=x.groups,invalid=x.k.dependencies.invalid)
    d=x.d
    snap=(;prefix=d.before,permissions=(;mode),protection=(;remaining=rem))
    R.proposal(x.book,d,commands,(;offer),groups,snap,invalid)
end
observe(f,c=command)=T.PublicObservation("opaque","segment",f,"NOT_FINISHED",0,1,G.action(c),[1,2,7],false)

function step(x,masks)
    (;d,book,groups,k)=x
    obs=observe([d.frame])
    commands=[command,other]
    forecasts=D.forecasts(d,obs,d.before,commands)
    route=G.prepare(book,obs,d.before,commands,forecasts,(),8;
        assess_value=true,review_sources=true,observations=d.samples)
    capture=Ref{Any}(nothing)
    plan=X.prepare(k,d,book,obs,commands,forecasts,route,8,groups,"build";mode=:full,readers=capture)
    q=plan.whole_trial
    @test q==probe(x)
    ballot=R.ballot(d.before,q)
    service=T.ServiceRound()
    push!(service.remaining,ballot.whole_probe.question)
    service.number=2
    ar=T.task_arbitration((;action=G.action(other),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        generated_offers=route.offers,open_questions=(plan.offers...,ballot),
        compatible_service_votes=true,source_routes=true,service)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),d.before,(),nothing)
    order=X.freeze(plan,ar,contracts;readers=capture[])
    @test order.whole_admission.served && order.whole_admission.ranked
    @test !order.authority && length(filter(c->hasproperty(c,:whole_probe),contracts))==1
    @test_throws ErrorException R.admission((;d.before),ar,contracts)
    @test_throws ErrorException R.admission(plan,ar,())
    record=Dict{String,Any}("search_experiment"=>order,"generated_route"=>G.freeze(route,ar;
        lookup=extra->D.forecasts(d,obs,d.before,extra)))
    ticket=(;decision_record=record,dispatch_scope=(;remaining=8),
        decision=(;ranked=[(;action=G.action(c)) for c in commands]),arbitration=(;ar.served,ar.ranking_ready,contracts))
    @test X.authorize(k,book,d,groups,ticket,obs,d.before,ar.choice.action)
    @test_throws ErrorException R.check_admission(merge(order,(;selected=other)),ticket.arbitration)
    entry=(;observation=obs,event=Dict("event_id"=>d.before))
    after=observe(frames(masks))
    event="e"*string(length(d.samples)+1)
    result=(;observation=after,event=Dict("before_ref"=>d.before,"event_id"=>event,
        "action"=>after.action,"completion"=>"confirmed"))
    @test X.checked(restore(order))===true
    G.settle!(book,record["generated_route"],entry,result)
    measured=X.measure(order,entry,result,groups)
    paid=X.pay!(k,book,order,entry,result,groups,measured)
    @test paid==X.pay!(k,book,order,entry,result,groups,measured)
    D.advance!(d,T.AdjacentEffects.action_frame_diff(event,d.before,command,d.frame,after.frames))
    (;order,paid,ar,contracts)
end

@testset "用真实上下文分歧登记，保护冻结与供给者独立撤票" begin
    x=setup()
    q=probe(x)
    @test q.paths==[[1,2],[1,3]] && q.proof.failure.covers==[3]
    @test q.proof.boundaries==[[1],[2]] && q.proof.outputs==[[1],[2]]
    @test q.proof.spans[1].legs==[[1,2,3,4,5],[1,2,6,4,7]]
    @test isnothing(probe(x;rem=1)) && isnothing(probe(x;commands=[other]))
    @test isnothing(probe(x;groups=Dict())) && isnothing(probe(x;invalid=Set(["g1"])))
    @test isnothing(probe(x;offer=(;kind="prepare")))
    blocked=(;offer=nothing,rebind=(;status="withdrawn"))
    snap=(;prefix=x.d.before,permissions=(;mode="full"),protection=(;remaining=8))
    @test isnothing(R.proposal(x.book,x.d,[command],blocked,x.groups,snap,Set{String}()))
    for mode in ("shadow","no_discovery","no_retention","no_opportunity")
        @test isnothing(probe(x;mode))
    end
    @test isempty(x.book.stats)
    # Identity substitution, role permutation and association preserve
    # the result. Ordered ports and repeated occurrences remain explicit.
    for paths in ([[1],[2,3]],[[1,2],[3]],[[2,3],[1]],[[3,1],[2]],[[2,1],[1,3]])
        witness=Dict(1=>[1,2],2=>[1,3],3=>[2,3])
        code=R.wiring("r",paths)
        @test isempty(R.evaluate(code.term,[witness[p] for p in code.sites]))
        @test [code.sites[row] for row in code.slots]==paths
        @test length(code.graph.wires)==2sum(length,paths)-1
    end
    prior=R.ballot(x.d.before,q)
    service=T.ServiceRound()
    push!(service.remaining,T.service_question_key(:base,("coverage",other)))
    service.number=2
    withdrawn=T.task_arbitration((;action=G.action(other),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=(prior,),compatible_service_votes=true,source_routes=true,service)
    cold=R.admission((;before=x.d.before,whole_trial=q),withdrawn,())
    @test !cold.served && !cold.ranked
    order=(;before=x.d.before,whole_trial=q,whole_admission=cold,selected=other,reads=D.source_ids(x.d))
    unissued=R.payment(order,"e2",before,(;frames=frames(a)),x.groups,"continuous")
    @test unissued.status=="not_issued" && isnothing(unissued.gain) && isempty(unissued.actual)
    @test_throws ErrorException T.task_arbitration((;action=G.action(other),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=(merge(prior,(;factor_probe=prior.whole_probe)),),source_routes=true)
    @test R.evaluate(R.wiring("e",[[1,2],[1,3]]).term,[[1,2],[1,3],[2,3]])==[]
    @test_throws ArgumentError R.incidence("e","z",q.paths,Int[])
end


const exchange_case=Ref{Any}()
@testset "替换方案事前绑定，外域和未实发不付证据" begin
    # The wider family needs 77 visits and stays pending at 64.
    @test isnothing(probe(setup([3,5,6,9,10,12])))
    x=setup([3,5,6,9,10])
    before_offer=probe(x)
    @test before_offer.version==2 && before_offer.substituted_position==1
    @test before_offer.paths==[[1,2],[1,3]]
    proposed=before_offer.proof.substitutions
    @test length(proposed)==2 && all(p->p.active,proposed)
    @test first(proposed).sites==[2,4] && last(proposed).sites==[3,5]
    @test all(p->length(p.witnesses)==length(p.contexts)==2,proposed)
    @test isempty(intersect(first(proposed).output,last(proposed).output))
    altered=copy(before)
    altered[4]=1
    @test_throws ErrorException R.substituted(before_offer,altered,(),false,"unknown",[])
    x.d.frame[4]=1
    partial=probe(x)
    @test partial.substituted_position==2
    @test !first(partial.proof.substitutions).active && last(partial.proof.substitutions).active
    @test [r.status for r in R.substituted(partial,x.d.frame,(),false,"unknown",[])]==["outside","unknown"]
    x.d.frame[4]=0
    N.with_backend(N.contract()) do
        case=step(x,[3,5,6,0,10])
        @test case.order.whole_trial==before_offer
        outcomes=case.paid.whole_trial.substitutions
        @test [r.status for r in outcomes]==["differs","agrees"]
        @test first(outcomes).views==[Int[],[2],Int[]]
        @test case.paid.whole_trial.status=="supported"
        @test all(r->r.status=="unknown",R.payment(case.order,"e2",before,(;),x.groups,"isolated").substitutions)
        next=probe(x)
        @test next.stage=="reused" && next.problem==before_offer.problem
        @test next.exchange_failures==[(;position=1,event="e2",original=[true,true,false],
            replacement=[false,true,false])]
        @test next.substituted_position==2
        @test [r.status for r in R.substituted(next,x.d.frame,(),false,"unknown",[])]==["withdrawn","unknown"]
        exchange_case[]=case
    end
end

@testset "跨层恢复局部绑定、独立复用与撤去末证" begin
    N.with_backend(N.contract()) do
        x=setup()
        failed=step(x,b)
        @test failed.paid.whole_trial.status=="refuted"
        @test failed.paid.whole_trial.failure.slots==[1]
        @test R.restore(x.d,x.d.samples[1],x.d.samples[2:2],1,failed.order.whole_trial.paths,0).status==:pending
        for group in (nothing,"g1")
            unknown=R.payment(failed.order,"e2",before,(;frames=frames(a)),merge(x.groups,Dict("e2"=>group)),"continuous")
            @test unknown.status=="unknown" && isnothing(unknown.gain)
        end
        forced=R.payment(failed.order,"e2",before,(;frames=frames(fill(3,5))),x.groups,"continuous")
        @test forced.status=="refuted" && forced.gain== -1 && forced.failure.layer=="shared_witness"
        @test isnothing(probe(x;mode="no_failure")) || probe(x;mode="no_failure").stage!="revised"
        revised=step(x,b)
        @test revised.order.whole_trial.stage=="revised" && revised.order.whole_trial.edits==[[2,4]]
        @test revised.paid.whole_trial.status=="supported"
        x=merge(x,(;book=restore(x.book)))
        r=x.book.stats[R.index_key(command,1)]
        T.invalidate_dependents!(x.k.dependencies,[r.proofs.compact])
        @test r.proofs.grant ∉ x.k.dependencies.invalid
        @test probe(x).method=="expanded"
        raw=deepcopy(x.k.dependencies)
        T.invalidate_dependents!(raw,[r.proofs.raw])
        @test r.proofs.grant in raw.invalid
        used=step(x,b)
        @test used.order.whole_trial.stage=="reused" && used.paid.whole_trial.gain==1
        @test used.order.whole_trial.paths==revised.order.whole_trial.paths
        @test isnothing(probe(x))
        current=x.book.stats[R.index_key(command,1)]
        T.invalidate_dependents!(x.k.dependencies,[r.proofs.raw])
        @test all(k->k in x.k.dependencies.invalid,(current.proofs.grant,current.proofs.raw,current.proofs.compact))
        if haskey(ENV,"TDDE_WHOLE_CASES")
            T.atomic_json(ENV["TDDE_WHOLE_CASES"],(;version=2,chain=[failed,revised,used],exchange=exchange_case[]))
        end
    end
end
end

module FactorUseTests
using Test,TddESCat
const T=TddESCat
const F=T.FactorUses
const N=T.NativeActionCategory
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))

function entry(i,frame,action)
    event=Dict{String,Any}("event_id"=>"e$i","before_ref"=>"e$(i-1)","sequence"=>i,
        "completion"=>"confirmed","action"=>action,"response_blob"=>"blob$i")
    observation=T.PublicObservation("g","s",[frame],"NOT_FINISHED",0,1,action,[1,2,3],false)
    (;event,observation)
end
function scene(i,sites;mode="full",claimed=3,refuted=false,button=cld(first(sites),3))
    C=(button,-1,-1)
    action=Dict("id"=>button)
    base=ones(UInt8,1,10)
    signed=copy(base)
    signed[sites[2:end]].=2
    actual=copy(signed)
    actual[first(sites)]=refuted ? 1 : claimed
    a=entry(i,base,action)
    b=entry(i+1,actual,action)
    order=(;before="e$i",anchor="e1",selected=C,served=true,mode,
        choice=(;problem=string(first(sites)),binding="binding$i",sites,
            values=[claimed],reference=4,answers=[4]),
        reads=["e$j" for j in 1:i],build="v",catalog="c",menu=(),protection=(),seal="s$i")
    forecast=(;command=C,edits=[(0,k-1,0,1,2) for k in sites[2:end]],expects_empty=true)
    record=Dict{String,Any}("search_experiment"=>order,"action"=>action,"adjacent_effect"=>(;forecast))
    paid=(;event="e$(i+1)",order.before,order.seal,selected=C,boundary="continuous")
    (;a,b,order,record,paid)
end

function drive(k,book,groups,s;mutate=false)
    (;a,b,order,record,paid)=s
    p=F.freeze(k,book,record,a)
    record["factor_uses"]=restore(p)
    @test F.authorize(k,book,record,a)
    if mutate
        trial=deepcopy(record)
        empty!(trial["factor_uses"].uses)
        @test_throws ErrorException F.authorize(k,book,trial,a)
        @test_throws ErrorException F.feedback!(k,book,trial,a,b,groups,paid)
    end
    cold=restore(book)
    saved=deepcopy(k)
    checks=Dict("search_experiment"=>paid)
    feedback=F.settle!(k,book,record,checks,a,b,groups,nothing)
    old=(;row=T.parse_json(T.JSON.json(Dict("factor_uses"=>feedback))))
    @test feedback==F.settle!(saved,cold,record,checks,a,b,groups,old)
    (;p,feedback)
end

function bid(book,groups)
    c=(3,-1,-1)
    base=ones(UInt8,1,3)
    # A separate caller supplies all seven unlabelled Boolean inputs.
    # Its program and image have no coordinate or answer in common with
    # the two teaching applications beyond the abstract equality test.
    samples=[(;event="e$i",command=c,frame=fill(UInt8(i==12 ? 8 : 9),1,3),
               writes=Dict{Int,Int}()) for i in 2:12]
    d=(;anchor="e1",before="e12",frame=base,samples)
    forecasts=[(;command=c,effects=[(;phase=0,members=[(1,0),(2,0)],value=6)])]
    snapshot=(;anchor=d.anchor,prefix=d.before,permissions=(;mode="full"),protection=(;remaining=2))
    probe(;store=book,commands=[c],input=d,mode="full",remaining=2,offer=nothing,invalid=Set{String}(),roots=groups)=
        F.proposal(store,input,commands,forecasts,(;offer),roots,merge(snapshot,(;permissions=(;mode),
            protection=(;remaining,))),invalid)
    q=probe()
    @test !isnothing(q)
    isnothing(q) && return
    @test q.events==["e12","e11","e10"] && q.opportunity && !q.failed
    @test q.result==T.semantic_hash([8,6,6]) && q.sites==[2,3] && q.predicted==[6,6]
    @test q.guaranteed==4 && q==probe(store=restore(book))
    @test q==probe(mode="no_failure")
    @test isnothing(probe(remaining=1))
    @test isnothing(probe(commands=[(7,-1,-1)]))
    @test isnothing(probe(offer=(;kind="prepare")))
    @test isnothing(probe(offer=(;kind="continue")))
    @test isnothing(probe(invalid=Set([q.id])))
    @test isnothing(probe(invalid=Set(["g3"])))
    @test isnothing(probe(roots=Dict("e$i"=>"g3" for i in 1:12)))
    for mode in ("shadow","no_opportunity","no_retention","no_discovery")
        @test isnothing(probe(;mode))
    end
    plan=(;d.before,factor_trial=q)
    ballot=F.ballot(d.before,q)
    G=T.GeneratedRoutes
    basecmd=(2,-1,-1)
    service=T.ServiceRound()
    push!(service.remaining,ballot.factor_probe.question)
    service.number=2
    ar=T.task_arbitration((;action=G.action(basecmd),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=(ballot,),compatible_service_votes=true,source_routes=true,service)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),d.before,(),nothing)
    decision=F.admission(plan,ar,contracts)
    @test decision.ranked && decision.served && decision.changed && decision.without==basecmd
    order=(;plan...,selected=c,served=false,seal="test",reads=F.D.source_ids(d),factor_admission=decision)
    arb=(;ar.ranking_ready,ar.served,contracts)
    F.check_admission(restore(order),arb)
    @test_throws ErrorException F.check_admission(merge(order,(;selected=basecmd)),arb)
    @test_throws ErrorException F.check_admission(merge(order,(;factor_admission=merge(decision,(;ranked=false)))),arb)
    @test_throws ErrorException F.admission((;d.before),ar,contracts)
    @test_throws ErrorException F.admission(plan,ar,())
    observe(v;roots=groups,edge="continuous",request=order)=
        F.payment(request,"e13",(;frames=[v]),roots,edge)
    ok=observe(UInt8[8 6 6])
    @test ok.status=="supported" && ok.exact && !ok.original && !ok.removed
    @test ok.errors==0 && ok.previous==2
    outside=observe(UInt8[7 6 6])
    @test outside.errors==0 && outside.status=="refuted" && !outside.exact
    @test observe(UInt8[8 6 6];roots=merge(groups,Dict("e13"=>"g11"))).status=="unknown"
    @test observe(UInt8[8 6 6];edge="boundary").status=="unknown"
    @test observe(UInt8[8 6 6];request=merge(order,(;factor_admission=merge(decision,(;served=false))))).status=="not_issued"
    paid=(;event=ok.event,selected=c,factor_trial=ok)
    contract=only(filter(t->hasproperty(t,:factor_probe),contracts))
    @test T.question_result(contract,(),(;search_experiment=paid);event=ok.event)==(:resolved,:factor_measured)
    @test_throws ErrorException T.question_result(contract,(),(;search_experiment=paid);event="e14")
    fresh=restore(book)
    F.settle_trial!(fresh,order,paid,Set{String}())
    @test isnothing(probe(store=fresh))
    @test_throws ErrorException F.settle_trial!(fresh,order,paid,Set{String}())
    @test only(F.offered(merge(order,(;d.anchor)),[1,1,1],[1,1,1],nothing)).owner=="rebound"
    (;plan,order,ar,contract,paid,forecasts,d)
end

function scenario()
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    groups=Dict("e$i"=>"g$i" for i in 1:20)
    results=NamedTuple[]
    for (i,sites) in enumerate(([1,2,3],[1,2,3],[4,5,6],[4,5,6],[7,8,9],[7,8,9]))
        s=scene(1+i,sites;refuted=i==6)
        r=drive(k,book,groups,s;mutate=i==1)
        push!(results,r)
        @test r.feedback.retain && r.feedback.separation=="separate"
        @test length(only(r.p.uses).layers)==3 && r.feedback.state=="checked"
        @test_throws ErrorException F.feedback!(k,book,s.record,s.a,s.b,groups,s.paid)
        if i==4
            book=restore(book)
            bid(book,groups)
            # A new, disjoint row must not suppress the previous unsolved
            # members of the same command.
            other=scene(6,[7,8,9];button=2)
            q=F.freeze(k,book,other.record,other.a)
            @test [u.owner for u in q.uses]==["ballot","uncovered"]
        end
    end
    use(i)=only(results[i].p.uses)
    paid(i)=only(results[i].feedback.checked)
    @test all(x->x.scope=="unknown",use(1).layers)
    @test use(2).sources==["e3"]
    @test only(paid(1).edits).state=="repaired"
    @test only(paid(2).edits).teaching.state=="waiting"
    teaching=only(paid(4).edits).teaching
    @test teaching.state=="generated" && haskey(k.dependencies.owners,teaching.id)
    @test isnothing(only(use(4).edits).generated)
    child=only(use(5).edits).generated
    @test child.id==teaching.id && child.opportunity && child.image==[3,2,2]
    @test only(paid(5).edits).changed.correct
    @test results[5].feedback.surface_scores.proposed==0
    @test results[5].feedback.surface_scores.removed==2
    @test all(>(0),paid(5).comparison.references)
    @test !only(use(6).edits).generated.opportunity && !only(paid(6).edits).changed.correct
    later=scene(8,[7,8,9])
    @test isnothing(only(only(F.freeze(k,book,later.record,later.a).uses).edits).generated)
    another=scene(8,[8,9,10])
    T.invalidate_dependents!(k.dependencies,("g3",))
    @test teaching.id in k.dependencies.invalid
    @test isnothing(only(only(F.freeze(k,book,another.record,another.a).uses).edits).generated)
    for mode in ("shadow","no_retention","no_discovery")
        s=scene(8,[1,2,3];mode)
        t=drive(k,book,groups,s)
        @test mode=="no_discovery" ? t.feedback.state=="disabled" : !t.feedback.retain
    end
    groups["e9"]=groups["e5"]
    t=drive(k,book,groups,another)
    @test !t.feedback.retain && t.feedback.separation=="overlap"
end

function predecessor()
    s=scene(9,[7,8,9])
    snap=F.snapshot(s.order)
    work=T.joint_workspace(T.OnlineKnowledge())
    x=F.interface([1,2,3],["p","q","r"],[[2,0,0],[2,2,2],[1,1,0]])
    history=NamedTuple[]
    for i in 1:9
        layers=[F.factor!(work,snap,"trial$i",history,j,x.readings[j]) for j in 1:3]
        decision=F.consume(x,layers)
        actual=x.images[mod1(i,2)]
        observed=F.observe(x,decision,actual)
        push!(history,(;event="e$i",x.readings,observed.allowed))
        if i>=4
            @test decision.image==actual && decision.value==2
            @test length(layers[2].trace)==2 && first(layers[2].trace).factor.need=="reading"
            @test observed.comparisons==minimum(observed.counts)
        end
    end
end

function new_reading()
    x=F.interface([1,2],["u","v","s"],[[1,1],[2,2],[3,3]])
    view=F.mask_view(x,2)
    pair=F.mask_view(F.interface([1,2],["a","b","c"],[[1,1],[2,2],[3,1]]),2)
    firstrow=(;at=5,roots=["e3","g3"],sample=T.relation_example(view,1,[true,false]),raw=x.images)
    examples=[firstrow]
    obstruction=F.indistinguishable(examples)
    @test obstruction==[(1,1),(1,2)]
    # Two equal rows in tables with distinguishable contexts need no new
    # reading. Projection can already test for the extra row.
    a=(;sample=T.relation_example(pair,1,[true,true]))
    b=(;sample=T.relation_example(view,1,[false,false]))
    @test isempty(F.indistinguishable([a,b]))
    @test F.indistinguishable([b,(;sample=T.relation_example(view,1,[true,true]))])==[(1,1),(2,1)]
    d=(;anchor="e1",before="e4",samples=[(;event="e2",frame=UInt8[1 4]),
        (;event="e3",frame=UInt8[5 6]),(;event="e4",frame=UInt8[4 1])])
    prior=(;examples,obstruction,ports=Tuple{Int,Int}[],blocked=false,roots=["e3","g3"],support=String[])
    snap=F.snapshot(scene(4,[1,2,3]).order)
    work=T.joint_workspace(T.OnlineKnowledge())
    extension=F.language(work,d,x,snap,prior)
    @test extension.ports==[(1,-1)]
    @test extension.proof.columns==[[true,false]]
    @test extension.columns==[[false,true]]
    training=F.refined_examples(examples,extension)
    @test isempty(F.indistinguishable(training))
    @test F.indistinguishable(examples)==obstruction
    samples=[only(training).sample]
    solved=T.advance_relation!(T.relation_search(samples),samples)
    @test F.predicted_mask(solved.programs,F.refine_view(view,extension.columns))==[false,true]
    wrong=merge(d,(;before="e3"))
    @test_throws ErrorException F.language(work,wrong,x,snap,prior)
    @test isnothing(F.language(work,nothing,x,snap,prior).proof.port)
    @test isnothing(F.language(work,d,x,snap,merge(prior,(;blocked=true))).proof)
    @test_throws ErrorException F.earlier_value(d,1,-1,1)
    @test_throws ErrorException F.earlier_value(d,2,0,1)
    # A missing equality of two visible roles has priority over a longer
    # history. Neither the values nor a member address occurs in the wire.
    y=F.interface([1,2],["d","e","f","g"],[[1,1],[2,2],[7,8],[7,9]])
    row=merge(firstrow,(;raw=y.images,sample=T.relation_example(F.mask_view(y,2),1,[true,false])))
    proof=F.language(work,d,y,snap,merge(prior,(;examples=[row])))
    @test proof.ports==[(3,4)]
    push!(work.dependencies.invalid,"g3")
    @test_throws ErrorException F.language(work,d,x,snap,prior)
end

function compare_whole()
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    base=[1,1]
    x=F.interface([1,2],["signed","one","two"],[base,[2,2],[3,3]])
    rows=[(;definition=x,owner="opaque")]
    function issue(i,button;mode="full")
        order=scene(i,[1,2];button,mode).order
        uses=[(;valid=true,execution=(;image=nothing),edits=NamedTuple[],binding="u$i")]
        work=T.joint_workspace(k)
        selection=F.selection!(work,F.snapshot(order),book,order,rows,uses,base,base)
        (;order,plan=(;uses,selection,seal="plan$i"))
    end
    function opportunity(i,button,truth)
        ticket=issue(i,button)
        @test ticket==restore(issue(i,button))
        observed=fill(truth,2)
        paid=F.settle_selection!(k,book,ticket.order,ticket.plan,rows,base,base,observed,"e$(i+1)","g$(i+1)",true)
        @test paid.state=="measured"
        (;s=ticket.plan.selection,paid)
    end
    first=opportunity(1,1,2)
    @test !first.s.changed && first.paid.original>0
    hit=opportunity(2,1,2)
    @test hit.s.changed && hit.paid.net==1 && hit.paid.positions==2
    loss=opportunity(3,1,1)
    @test loss.paid.net == -1 && !isempty(loss.paid.retired)
    recovery=opportunity(4,1,2)
    @test !recovery.s.changed && !isempty(recovery.paid.restored)
    later=opportunity(5,1,2)
    @test later.paid.replayed && later.paid.net==1
    @test isnothing(issue(6,1;mode="no_retention").plan.selection)
    push!(k.dependencies.invalid,"u2")
    @test isempty(issue(6,1).plan.selection.sources)
    empty!(k.dependencies.invalid)
    # A global preference conflicts across two legitimate commands. No
    # previous value or producer name is hardwired in the policy.
    book=T.GeneratedRoutes.Memory(anchor="e1")
    trials=[opportunity(i,isodd(i) ? 1 : 2,isodd(i) ? 2 : 3) for i in 1:10]
    @test any(q->q.s.different && q.paid.intervention==1,trials)
    @test all(q->q.paid.selected==0,trials[7:end])
    @test all(q->q.s.factor.solution.need=="verify",trials[3:end])
    @test_throws ErrorException issue(2,1)
    ticket=issue(11,1)
    @test_throws ErrorException F.settle_selection!(k,book,ticket.order,ticket.plan,rows,
        base,base,[2,2],"e12","g3",true)
    @test issue(11,1)==ticket
    # No ordering can resolve tied incompatible images, including after
    # a permutation of the role ids. A cheaper local error is insufficient.
    ledger=Dict("a"=>(1,-1),"b"=>(-1,10))
    marks=Dict("a"=>2,"b"=>3,"signed"=>1)
    @test F.instruction(ledger,collect(keys(marks)),marks,[]).id=="signed"
    tie=Dict("a"=>(1,0),"b"=>(1,0))
    @test !F.instruction(tie,sort!(collect(keys(marks))),marks,[]).agreed
    @test !F.instruction(tie,sort!(collect(keys(marks));rev=true),marks,[]).agreed
end

@testset "签发前多用途、独立修订、同题删法重放与失效" begin
    compare_whole()
    scenario()
    predecessor()
    new_reading()
    N.with_backend(N.contract()) do
        compare_whole()
        scenario()
        predecessor()
        new_reading()
    end
end
end

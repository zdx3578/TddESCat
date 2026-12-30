module UnifiedSearchTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
const G=T.GeneratedReads
const A=T.AdjacentEffects

function snap(prefix="e1";phase=:after)
    (;prefix,anchor="e0",phase,menu=[1,2],generation=0,protection=(),permissions=(),
      build="fixture",catalog="v1")
end

@testset "统一入口拒绝未来和无权限快照" begin
    @test isdefined(T,:advance_search!)
    @test_throws ArgumentError T.advance_search!(T.OnlineKnowledge(),snap(),
        (;kind=:before_use,origin="e1"))
    @test_throws ArgumentError T.advance_search!(T.OnlineKnowledge(),merge(snap(),(;permissions=nothing)),
        (;kind=:receipt,origin="e1"))
    @test_throws ArgumentError T.advance_search!(T.OnlineKnowledge(),snap(),
        (;kind=:receipt,origin="e2"))
end

@testset "原生登记、可算与可调分层" begin
    N.with_backend(N.contract()) do
        book=T.search_inventory()
        @test length(book.operations)==794
        @test book.operations["PreCompose"].uses==174
        @test book.operations["PreCompose"].weight==100
        @test T.native_search_status(book,"PreCompose","squares")==:ready
        @test T.native_search_status(book,"KernelObject","squares")==:not_computable
        @test T.native_search_status(book,"Unknown","factor")==:unlisted
        @test T.native_search_status(book,"PreCompose","unbound")==:missing_adapter
        @test T.search_inventory()===book
    end
end

@testset "联合矛盾与续算不可变更端点" begin
    choices=[Set([1,2]),Set([2,3]),Set([1,3])]
    event=T.JointUse("e1",["a","b","c"],[[1,1,2],[1,2,2]],choices;limit=1)
    k=T.OnlineKnowledge()
    first=T.advance_search!(k,snap(),event)
    @test first.status==:pending
    @test first.proof.first.core==[1,2,3]
    answer=T.advance_search!(k,snap(),T.resume_search(event,first))
    @test answer.status==:ready
    @test answer.proof.minimal==[[1],[2]]
    @test T.advance_search!(k,snap(),event)==answer
    @test_throws ArgumentError T.advance_search!(k,snap(),
        T.JointUse("e1",["b","a","c"],event.columns,choices))
    @test T.advance_search!(k,snap("e2"),
        T.JointUse("e2",["a","b","c"],[[1,1,1]],choices)).status==:exhausted
end

restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))

function input(n,frames)
    c=iszero(n) ? 0 : isodd(n) ? 1 : 2
    event=Dict{String,Any}("event_id"=>"e$n","before_ref"=>(iszero(n) ? nothing : "e$(n-1)"),
        "sequence"=>n,"action"=>Dict("id"=>c),"response_blob"=>"b$n","completion"=>"confirmed",
        "command_ref"=>"command$n")
    observation=T.PublicObservation("anonymous","session",frames,"NOT_FINISHED",0,1,Dict("id"=>c),[1,2],false)
    (;event,observation)
end

function advance_test!(k,d,before,after,n;after_seal=nothing)
    e=after.event
    prior=before.observation
    G.refresh!(d,k,prior,d.before)
    reader=T.freeze_generated_reads(d,k.dependencies,prior,d.before,e["action"])
    issue=T.freeze_search(k,prior,reader,n)
    choice=(;action=e["action"],source=:audit,question="replay",control=false)
    full=Dict{String,Any}("generated_reads"=>reader,"generated_read_version"=>reader.version,
        T.SEARCH_TICKET=>issue)
    ticket=T.receipt_dispatch_inputs(full,"digest",d.before,nothing,choice)
    @test ticket.decision_record==full
    @test T.verify_search(k,prior,ticket.decision_record,n)
    @test_throws ErrorException T.verify_search(k,prior,merge(full,Dict(T.SEARCH_TICKET=>merge(issue,(;command=(5,-1,-1))))),n)
    isnothing(after_seal) || after_seal(issue)
    facts=T.observed_effects(before,after)
    push!(k.trials,T.PublicTrial(T.motion_example(before,after),after.observation.action,facts))
    T.read_action_object!(k.dependencies,before,after,facts.pattern,"d$n",(),Dict())
    verdict=T.settle_generated_reads!(k.dependencies,prior,after.observation,e,reader)
    result=T.settle_search!(k,issue,reader,after.observation,e,verdict.status,nothing)
    @test result==T.settle_search!(k,issue,reader,after.observation,e,verdict.status,nothing)
    @test_throws ArgumentError T.settle_search!(k,issue,reader,after.observation,
        merge(e,Dict("response_blob"=>"another")),verdict.status,nothing)
    @test d.before==e["event_id"]
    fresh=G.History()
    G.refresh!(fresh,k,after.observation,e["event_id"])
    @test T.check_partition(d.paths,fresh.paths)
    @test d.words==fresh.words && d.word_index==fresh.word_index && G.source_ids(d)==G.source_ids(fresh)
    (;issue,result)
end

function receipt_test(mode)
    d=G.History()
    k=T.OnlineKnowledge()
    entries=[input(0,[UInt8[2 2 2 2 2 2]]),
        input(1,[UInt8[5 2 2 2 2 2]]),
        input(2,[UInt8[5 3 2 2 2 2],UInt8[5 2 2 2 2 2]]),
        input(3,[UInt8[5 2 3 4 2 2],UInt8[5 2 2 2 2 2]]),
        input(4,[UInt8[5 2 2 2 5 2]])]
    G.begin!(d,"e0",last(entries[1].observation.frames))
    Base.ScopedValues.with(T.SEARCH_HISTORY=>d,T.SEARCH_MODE=>mode) do
        first=advance_test!(k,d,entries[1],entries[2],1)
        @test first.result.trial=="verified" && !first.result.applied && isempty(first.issue.plans)
        @test first.result.result.trigger==(mode in (:no_discovery,:no_opportunity) ? "masked" : "opportunity")
        next=advance_test!(k,d,entries[2],entries[3],2)
        @test next.result.trial=="conflict" && !next.result.applied
        if mode in (:full,:shadow)
            @test next.result.result.trigger=="failure"
            @test next.result.revoked==[only(first.result.plans).id]
            @test only(next.result.revoked) in k.dependencies.invalid
            @test next.result.result.keys==[[1],[2],[3]]
            restored=restore(k)
            @test T.construction_release(restored.constructions)==T.construction_release(k.constructions)
            @test restored.constructions.search_events==k.constructions.search_events
            k=restored
        end
        third=advance_test!(k,d,entries[3],entries[4],3)
        if mode in (:full,:shadow)
            @test third.result.trial=="conflict"
            @test all(t->t.valid,third.result.alternatives)
            @test length(third.result.revoked)==1 && !(last(third.issue.plans).id in k.dependencies.invalid)
        end
        final=advance_test!(k,d,entries[4],entries[5],4)
        @test !final.result.applied || mode ∉ (:no_discovery,:no_retention,:shadow)
        mode==:full && @test final.result.applied
        mode==:no_retention && @test isempty(final.result.plans)
        (;first,next,third,final)
    end
end

@testset "实收触发与实际取用、撤证、续跑和单项遮蔽" begin
    N.with_backend(N.contract()) do
        for mode in T.SEARCH_MODES
            receipt_test(mode)
        end
    end
end

function method_inputs()
    values=fill(UInt8(2),1,18)
    e=[input(0,[copy(values)])]
    for i in 1:10
        first=copy(values)
        if iseven(i) && i>=4
            first[17]=iszero(i%4) ? 4 : 2
            values=first
        elseif i==1
            first[1]=5
            values=first
        elseif i==2
            first[2]=3
        else
            first[i]=3
            first[i+1]=4
        end
        push!(e,input(i,[first,copy(values)]))
    end
    e
end

function test_outstanding(withdraw_at,kind)
    d=G.History()
    k=T.OnlineKnowledge()
    e=method_inputs()
    G.begin!(d,"e0",last(e[1].observation.frames))
    retired=Ref("")
    function retire(issue)
        id=if kind===:method
            @test issue.method.enabled
            issue.method.id
        elseif kind===:sibling
            @test length(issue.plans)>1
            last(issue.plans).id
        else
            first(issue.plans).id
        end
        retired[]=id
        origin="e$withdraw_at"
        after=(;prefix=origin,anchor=issue.anchor,phase=:after,menu=issue.menu,
            generation=k.dependencies.generation,protection=issue.protection,permissions=issue.reads,
            build=issue.build,catalog=issue.catalog)
        revoke=T.SearchWithdrawal(:withdrawal,origin,[id])
        effect=T.advance_search!(k,after,revoke)
        @test id in k.dependencies.invalid && effect.status===:withdrawn
        @test T.advance_search!(k,after,revoke)==effect
        before=merge(after,(;phase=:before,prefix=issue.prefix,generation=k.dependencies.generation))
        next=T.advance_search!(k,before,T.SearchBefore(:before_use,issue.prefix,issue.command,
            issue.sequence,issue.reads))
        @test id in next.invalid
        @test isnothing(next.method) || next.method.id!=id
        @test all(p->p.id!=id,next.plans)
    end
    Base.ScopedValues.with(T.SEARCH_HISTORY=>d,T.SEARCH_MODE=>:full) do
        for i in 1:withdraw_at-1
            advance_test!(k,d,e[i],e[i+1],i)
        end
        n=withdraw_at
        stale=advance_test!(k,d,e[n],e[n+1],n;after_seal=retire)
        @test stale.result==(;status="withdrawn",source=stale.issue.seal)
        @test isempty(k.constructions.search_events[T.search_slot("e$n")].plans)
        @test retired[] in k.dependencies.invalid
        k=restore(k)
        next=advance_test!(k,d,e[n+1],e[n+2],n+1)
        @test isempty(next.issue.plans) && isnothing(next.issue.method)
        @test !next.result.applied && !next.result.method.applied
        @test next.result.method.revisions==0
        @test retired[] in k.dependencies.invalid
    end
end

@testset "发令后到实收前撤证不再采用、计功或继承原程序" begin
    for (at,kind) in ((2,:primary),(3,:sibling),(7,:method))
        @testset "$kind" begin
            test_outstanding(at,kind)
        end
    end
    N.with_backend(N.contract()) do
        test_outstanding(7,:method)
    end
end

@testset "等待的依据在发令后失去登记，不得把后继计成该等待项的支持" begin
    k=T.OnlineKnowledge()
    reader=(;anchor="e0",reads=["e0"],command=(1,-1,-1),rows=[(;prior=1,sites=[1],
        conflict=nothing,status="missing_read")])
    requests=T.observed_requests(k,reader)
    open=T.settle_requests!(k,(;reader.anchor,reader.reads,reader.command,requests),reader,nothing,"e1")
    id=only(open).id
    reads=["e0","e1"]
    next=merge(reader,(;reads))
    snapshot=merge(snap("e1";phase=:before),(;reader=next,permissions=reads,protection=(1,2)))
    issue=T.advance_search!(k,snapshot,T.SearchBefore(:before_use,"e1",next.command,2,reads))
    @test only(issue.requests).old==id
    obs=merge(snapshot,(;phase=:after,prefix="e2"))
    @test T.live_search_issue(k,obs,issue)
    T.forget_consumer!(k.dependencies,id)
    @test !T.live_search_issue(k,obs,issue)
    origin=G.Fiber([1,2],Int[])
    shared=G.refine([origin],Dict(1=>G.token(1,2)))
    streams=Dict(1=>G.Word([(1,1,2)]))
    event=T.ObservedRefinement(:receipt,"e2",issue,[origin],shared,streams,Dict(1=>1))
    refused=T.advance_search!(k,obs,event)
    @test refused.record==(;status="withdrawn",source=issue.seal)
    @test T.check_partition(refused.groups,G.refine([origin],event.actual))
    @test haskey(k.constructions.search_frontiers,id)
    @test T.advance_search!(k,obs,event).record==refused.record
    event.actual[1]=2
    @test_throws ArgumentError T.advance_search!(k,obs,event)
end

@testset "重复修订产生受保护的生成程序，必须先独立检验再用" begin
    @test T.UNIFIED_SEARCH_VERSION==2
    @test isdefined(T,:revise_search_method!)
    if isdefined(T,:revise_search_method!)
        N.with_backend(N.contract()) do
            for mode in (:full,:shadow,:no_retention,:no_failure)
                k=T.OnlineKnowledge()
                d=G.History()
                e=method_inputs()
                G.begin!(d,"e0",last(e[1].observation.frames))
                trial=Base.ScopedValues.with(T.SEARCH_HISTORY=>d,T.SEARCH_MODE=>mode) do
                    steps=NamedTuple[]
                    for i in 1:10
                        push!(steps,advance_test!(k,d,e[i],e[i+1],i))
                        i==5 && (k=restore(k))
                    end
                    steps
                end
                if mode in (:no_failure,:no_retention)
                    @test all(t->isnothing(t.issue.method) && isnothing(t.result.method.next),trial)
                    continue
                end
                @test all(t->isnothing(t.issue.method),trial[1:3])
                learned=trial[3].result.method
                @test learned.solved && learned.revisions==2
                @test learned.bases==[[2],[3]]
                @test trial[4].issue.method==learned.next && !learned.next.enabled
                @test trial[5].result.method.gain && !trial[5].result.method.applied
                @test trial[6].issue.method.enabled && trial[6].issue.method.confirmed=="e5"
                @test trial[7].result.method.applied==(mode==:full)
                @test trial[7].result.method.gain && !trial[7].result.applied
                @test all(t->t.result.method.next===nothing ||
                    t.result.method.next.source==t.result.root.origin.origin,trial)
            end
        end
    end
end

@testset "原生反例引导最小解、并列回代与游标来源" begin
    k=T.OnlineKnowledge()
    view=snap()
    streams=Dict(1=>[(1,2,1)],2=>[(1,3,2)],3=>[(2,3,2)])
    parent=[1,1,1,1]
    paid=[1,1,1,0]
    labels=[1,2,3,4]
    N.with_backend(N.contract()) do
        pending=T.search_minima(k,view,streams,parent,paid,labels;limit=1)
        @test pending.status==:pending
        proof=T.search_minima(k,view,streams,parent,paid,labels;resume=restore(pending.cursor))
        @test proof.status==:ready && [row.fields for row in proof.good]==[[1,2],[1,3]]
        @test_throws ArgumentError T.search_minima(k,snap("e2"),streams,parent,paid,labels;resume=pending.cursor)
        @test_throws ArgumentError T.search_minima(k,view,streams,parent,paid,reverse(labels);resume=pending.cursor)
        @test_throws ArgumentError T.search_minima(k,merge(view,(;generation=1)),streams,parent,paid,labels;resume=pending.cursor)
        @test_throws ArgumentError T.search_parents([G.Fiber([1,1],Int[])],2)
        @test_throws ErrorException T.check_partition([G.Fiber([1],[1])],[G.Fiber([1],[2])])
    end
end

function test_newly_grounded_route()
    # Both source consumers compute the same three-way decision. A direct
    # consumer must not hide a grounded path through newly retained origins.
    for label in (:a_direct,:z_direct)
        book=T.compute_capabilities(;retained=true)
        direct=T.register_capability!(book,label,:source_independence,(:groups,:event,:sources),
            T.assess_source_independence,
            (v,g,e,s)->T.check_independence_witness(v,T.read_confirmation_origins(g,e,s),e,s);
            meaning=T.INDEPENDENCE_MEANING)
        request=T.SearchBinding("e1",book,T.INDEPENDENCE_MEANING,
            (;groups=nothing,event=nothing,sources=nothing,retained=nothing);
            requirements=T.ORIGIN_REQUIREMENTS,added=:retained,plan_only=true)
        found=T.advance_search!(book,snap(),request)
        @test found.status===:ready
        if found.status===:ready
            @test map(c->c.name,found.plan.steps)==[:reuse_verified_origins,:assess_source_independence]
            groups=Dict{String,Union{String,Nothing}}("e1"=>"c1","e0"=>"c0")
            access=T.OriginAccess(groups,Tuple{String,Int,Union{Nothing,String}}[])
            retained=T.PriorOrigins("e0"=>(1,"c0"))
            result=T.execute_capability(found.plan,(;groups=access,event="e1",sources=["e0"],retained))
            @test result.status===:separate
            @test ("e0",1,"c0") in access.observed
            @test result==direct.run(access,"e1",["e0"])
            @test direct.verify(result,access,"e1",["e0"])
        end
        T.withdraw_capability!(book,:reuse_verified_origins,1)
        @test T.advance_search!(book,snap(),request).status===:waiting
    end
end

function test_nested_change()
    result=T.CapabilityMeaning(:map,:count,:finite,:all,:reject,:check,:cardinality)
    leg=T.CapabilityMeaning(:partial_map,:argument,:finite,:all,:reject,:check,:port)
    book=T.ComputeCapabilities()
    seen=Symbol[]
    function wire(name,out,args;meaning=leg,guard=false)
        run(x...)=begin
            push!(seen,name)
            guard && throw(T.SearchGuard(:missing_member))
            first(x)
        end
        T.register_capability!(book,name,out,args,run,(v,x...)->v==first(x);meaning)
    end
    wire(:a_old,:answer,(:base,);meaning=result)
    wire(:a_shortcut,:bridge,(:base,))
    wire(:b_first,:part,(:added,))
    wire(:c_guard,:bridge,(:part,);guard=true)
    wire(:d_next,:bridge,(:part,:base))
    wire(:z_dependent,:answer,(:bridge,);meaning=result)
    wire(:unrelated,:unused,(:added,))
    wire(:cycle,:bridge,(:answer,:part))
    query=T.SearchBinding("e1",book,result,(;base=3,added=3);added=:added)
    outcome=T.advance_search!(book,snap(),query)
    @test outcome.status===:ready
    if outcome.status===:ready
        @test map(c->c.name,outcome.plan.steps)==[:b_first,:d_next,:z_dependent]
        @test outcome.value==3
        @test all(in((:b_first,:c_guard,:d_next,:z_dependent)),seen)
    end
    T.withdraw_capability!(book,:d_next,1)
    empty!(seen)
    failed=T.advance_search!(book,snap(),query)
    @test failed.status===:waiting && failed.reason===:guard
    @test seen==[:b_first,:c_guard]

    T.withdraw_capability!(book,:c_guard,1)
    wire(:requires_receipt,:bridge,(:part,:receipt))
    empty!(seen)
    waiting=T.advance_search!(book,snap(),query)
    @test waiting.status===:waiting
    @test any(r->r.output===:bridge && :receipt in r.missing,waiting.unmet)
    @test isempty(seen)
    received=T.SearchBinding("e1",book,result,(;base=3,added=3,receipt=3);added=:added)
    ready=T.advance_search!(book,snap(),received)
    @test ready.status===:ready && ready.value==3
    @test seen==[:b_first,:requires_receipt,:z_dependent]
end

@testset "新输入经多级复合到达真实消费者，不受旧直达路径遮蔽" begin
    test_newly_grounded_route()
    test_nested_change()
    N.with_backend(N.contract()) do
        test_newly_grounded_route()
        test_nested_change()
    end
end


# Independent finite check. First enumerate single-owner subgraphs, then
# mark all supersets that admit at least one such acyclic proof using the
# new input. Irrelevant or cyclic branches cannot taint the root.
function addition_grid()
    rules=((:a,(:base,)),(:a,(:added,)),(:a,(:b,)),
           (:b,(:a,)),(:b,(:base,)),(:b,(:answer,:added)),
           (:c,(:added,:b)),(:answer,(:base,)),(:answer,(:a,:b)),
           (:answer,(:c,)),(:c,(:base,:a)))
    edge(i)=1<<(i-1)
    width=1<<length(rules)
    expected=falses(width)
    for mask in 1:width-1
        ids=[i for i in eachindex(rules) if mask & edge(i)!=0]
        allunique(first(rules[i]) for i in ids) || continue
        known=Dict(:base=>false,:added=>true)
        for pass in 1:length(ids)
            for i in ids
                (output,inputs)=rules[i]
                all(x->haskey(known,x),inputs) || continue
                known[output]=any(x->known[x],inputs)
            end
        end
        expected[mask+1]=get(known,:answer,false)
    end
    for i in eachindex(rules), mask in 0:width-1
        expected[mask+1] && (expected[(mask | edge(i))+1]=true)
    end
    purpose=T.CapabilityMeaning(:map,:bool,:finite,:all,:reject,:check,:result)
    arg=T.CapabilityMeaning(:map,:bool,:finite,:all,:reject,:check,:part)
    for (reverse_names,guard) in ((false,0),(true,0),(true,4))
        catalogue=T.ComputeCapabilities()
        names=[Symbol("n",lpad(reverse_names ? width-i : i,4,'0')) for i in eachindex(rules)]
        for (i,(output,inputs)) in enumerate(rules)
            op=let blocked=i==guard
                (x...)->(blocked ? throw(T.SearchGuard(:unavailable)) : any(x))
            end
            T.register_capability!(catalogue,names[i],output,inputs,op,(v,x...)->v===any(x);
                                   meaning=output==:answer ? purpose : arg)
        end
        query=T.SearchBinding("e1",catalogue,purpose,(;base=false,added=true);added=:added)
        mismatch=Int[]
        for mask in 0:width-1
            empty!(catalogue.withdrawn)
            for i in eachindex(rules)
                mask & edge(i)==0 && T.withdraw_capability!(catalogue,names[i],1)
            end
            actual=T.advance_search!(catalogue,snap(),query)
            required=expected[(iszero(guard) ? mask : mask & ~edge(guard))+1]
            valid=required ? actual.status===:ready && actual.value===true : actual.status===:waiting
            valid || push!(mismatch,mask)
        end
        @test isempty(mismatch)
    end
end

@testset "逐个删边、反排名称和守卫拒绝后，正向搜索等价于有限无环证明" begin
    addition_grid()
end

function test_origin_consumer()
    groups=Dict("e1"=>"c1","e0"=>"c0","e2"=>nothing,"a"=>"c1")
    direct(g,e,s)=T.assess_source_independence(T.read_confirmation_origins(g,e,s),e,s)
    function verify(v,g,e,s)
        raw=Dict{String,Union{Nothing,String}}(e=>T.confirmation_group(g,e))
        for ref in s
            raw[ref]=T.confirmation_group(g,ref)
        end
        T.check_independence_witness(v,raw,e,s)
    end
    function reader(name,run,check)
        book=T.compute_capabilities(;retained=true)
        T.register_capability!(book,name,:source_independence,(:groups,:event,:sources),
            run,check;meaning=T.INDEPENDENCE_MEANING)
        T.receipt_sources(groups,"e1";routing=true,catalog=book)
    end
    for label in (:a_direct,:z_direct)
        s=reader(label,direct,verify)
        for refs in (["e0"],["a","e0","e1","e2","z"],["e2"],String[])
            T.consume_source_declaration!(s,refs)
            expected=T.assess_source_independence(groups,"e1",refs)
            @test last(s.proofs)==(;reads=refs,expected...)
        end
        route=s.routing
        @test first(route.calls).active.frozen.path===:base
        @test all(c->c.active.frozen.path===:reuse && c.comparison.status===:same_witness,route.calls[2:end])
        @test route.calls[2].active.checked==[1,2,3,1,4,5]
        @test route.calls[2].active.by_slot==[1,0,1,0,0]
        @test length(route.retained)==5
        selected=label===:a_direct
        @test any(c->c.name==label,route.published[1].readers)==selected
        @test any(c->c.name==label,route.published[2].steps)==selected
        T.withdraw_capability!(route.catalog,label,1)
        if selected
            @test_throws "withdrawn" T.outside_confirmation_sources(s,"e1",["e0"])
            @test_throws "withdrawn" T.outside_confirmation_sources(s,"e1",["e2"])
        else
            @test T.outside_confirmation_sources(s,"e1",["e0"])
        end
    end
    # A checker accepting a wrong verdict or skipping the second event
    # read cannot obtain a reusable slot even when the types agree.
    bad(g,e,s)=merge(direct(g,e,s),(;status=:overlap))
    trust(v,g,e,s)=(T.read_confirmation_origins(g,e,s);true)
    for (run,check,refs,reason) in ((bad,trust,["e0"],"origin witness"),
                                    (direct,trust,["e1"],"Missing source access"))
        s=reader(:a_direct,run,check)
        @test_throws reason T.consume_source_declaration!(s,refs)
        @test isempty(s.proofs) && isempty(s.routing.retained) && isempty(s.routing.calls)
        @test isnothing(s.routing.base)
    end
end

@testset "独立读数可以由融合实现提供，逐槽复核后才允许下游使用" begin
    test_origin_consumer()
    N.with_backend(N.contract()) do
        test_origin_consumer()
    end
end

function test_plain_dependency()
    title=T.CapabilityMeaning(:map,:count,:finite,:all,:reject,:check,:result)
    part=T.CapabilityMeaning(:map,:count,:finite,:all,:reject,:check,:part)
    for typed in (false,true)
        book=T.ComputeCapabilities()
        T.register_capability!(book,:mid,:middle,(:new,),identity,isequal;meaning=typed ? part : nothing)
        T.register_capability!(book,:compose,:goal,(:middle,),identity,isequal;meaning=title)
        solve(args;added=nothing,requirements=())=T.advance_search!(book,snap(),
            T.SearchBinding("e1",book,title,args;added,requirements))
        @test solve((;)).status===:waiting
        back=solve((;new=2))
        forward=solve((;new=2);added=:new)
        @test back.status===:ready
        @test forward.status===:ready && forward.value==back.value==2
        @test solve((;new=2);added=:new,requirements=(:middle=>part,)).status===(typed ? :ready : :waiting)
        @test T.advance_search!(book,snap(),T.SearchBinding("e1",book,part,(;new=2);added=:new)).status===
            (typed ? :ready : :waiting)
        T.withdraw_capability!(book,:mid,1)
        @test solve((;new=2);added=:new).status===:waiting
    end
end

@testset "未作终端承诺的中间算子仍可按原契约正向接线" begin
    test_plain_dependency()
    N.with_backend(N.contract()) do
        test_plain_dependency()
    end
end

@testset "非专用消费者只能按契约调用有根复合" begin
    purpose=T.CapabilityMeaning(:map,:count,:finite,:all,:reject,:check,:cardinality)
    alien=T.CapabilityMeaning(:map,:distance,:finite,:all,:reject,:check,:cardinality)
    catalog=T.ComputeCapabilities()
    add(args...;meaning=purpose)=T.register_capability!(catalog,args...;meaning)
    add(:n9,:n,(:loop,),identity,isequal;meaning=alien)
    add(:n0,:n,(:loop,),identity,isequal)
    add(:l,:loop,(:n,),identity,isequal;meaning=alien)
    k=T.OnlineKnowledge()
    query(args;added=nothing)=T.advance_search!(k,snap(),T.SearchBinding("e1",catalog,purpose,args;added))
    @test query((;)).status==:waiting
    add(:guard,:n,(:input,),x->throw(T.SearchGuard(:out_of_range)),isequal)
    add(:ok,:n,(:input,),length,(n,x)->n==length(x))
    answer=query((;input=[1,2,3]))
    @test answer.status==:ready && answer.value==3 && length(answer.rejected)==1
    @test query((;input=[1,2]);added=:input).value==2
    push!(catalog.withdrawn,(:ok,1))
    @test query((;input=[3])).status==:waiting
    @test_throws ErrorException T.execute_capability(answer.plan,(;input=[1]))
    add(:broken,:n,(:input,),x->0,(v,x)->false)
    @test query((;input=[1])).status==:fault
    @test_throws ArgumentError query((;n=42))
    @test_throws ArgumentError T.checked_search_mode("unregistered")
end

end

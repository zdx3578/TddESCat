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

function advance_test!(k,d,before,after,n)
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

@testset "重复修订产生受保护的生成程序，必须先独立检验再用" begin
    @test T.UNIFIED_SEARCH_VERSION==2
    @test isdefined(T,:revise_search_method!)
    if isdefined(T,:revise_search_method!)
        N.with_backend(N.contract()) do
            for mode in (:full,:shadow,:no_retention,:no_failure)
                k=T.OnlineKnowledge()
                d=G.History()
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

using Test,TddESCat

function modifier_publication_fixture(version)
    T=TddESCat
    wire(x)=T.parse_json(T.JSON.json(x))
    records=Dict{String,Any}()
    load(ref)=records[ref]
    receipts=NamedTuple[]
    groups=Dict{String,String}()
    lineage=T.original_lineage()
    state(l,invalid=Set())=T.modifier_state(lineage,l,invalid;version)
    function window(l,n)
        activated=state(l)
        modifier=isempty(activated.active.claims) ? nothing : activated.active.program
        problems,methods=NamedTuple[],NamedTuple[]
        for i in 1:2
            event,before="e$n-$i","b$n-$i"
            groups[event]=event
            groups[before]=before
            needs=[(;action=Dict("id"=>k)) for k in 1:3]
            strategies=[(;event,before,group=event,prior_group=before,menu=[1,2,3,4])]
            cohort=T.response_digest(["menu",before,event])
            found=T.discover_preservation((;status=:insufficient_sources),needs,strategies;
                cohort,method_pairs=true,modifier,trace_order=version==2)
            push!(problems,(;cohort,needs,strategies,found.result...))
            push!(methods,(;cohort,found.audit))
        end
        menu=(;problems,methods)
        scope=(;game="game",window="w$n",revision=false,cutoff="cut$n")
        generator=(;version=3,parent=lineage.generator.definition,active=T.lineage_material(lineage),
            proposal=(;status=:insufficient_roots),transfer=(;status=:no_independent_target))
        report=T.modifier_diagnosis(menu,lineage,activated,l,Set(),scope,[],(;elapsed_ns=0,allocated=0))
        extra=version==2 ? (factors=T.method_factors(menu,(;status=:insufficient_sources),
            lineage.generator,report,l,Set()),) : (;)
        records[scope.window]=wire((;id=scope.window,game=scope.game,phase="settled",frozen=false,
            raw_cutoff=scope.cutoff,revision=false,cognition=(;open=Dict()),source_sequence=5n,
            previous_record=get(l,"cursor",nothing),interventions=[],
            discovery=(;version=5,menu,generator,modifier=report,sources=[],methods=[],learning="insufficient_sources",extra...)))
        return (;menu,report,scope)
    end
    function stage(l,n;invalid=Set(),sequence=5n+1,save=true)
        ref="w$n"
        event=wire((;event_id="trigger$sequence",action=(;id=1),sequence,version_refs=(;game="game")))
        tx=T.stage_cover_revisions(load,l,ref,event,groups,invalid)
        save && push!(receipts,(;before=l,after=tx.next,ref,event,invalid=sort!(String[invalid...]),tx.results))
        return tx.next
    end
    return (;state,window,stage,records,groups,receipts,lineage,wire)
end

@testset "修改方法在后续实参上生效、继续生成、撤证恢复" begin
    T=TddESCat
    (;state,window,stage,records,groups,receipts,lineage,wire)=modifier_publication_fixture(1)
    fresh=Dict{String,String}()
    w1=window(fresh,1)
    @test T.modifier_inputs(w1.menu,lineage.generator.definition)==T.modifier_inputs(wire(w1.menu),lineage.generator.definition)
    @test w1.report.status==:proposed
    @test w1.report.evidence.next.body.steps==(:first,)
    offered=stage(fresh,1)
    @test isempty(state(offered).active.claims)
    @test length(offered)==2
    @test length(stage(fresh,1;sequence=5,save=false))==1
    w2=window(offered,2)
    @test w2.report.status==:compared && [a.supplied for a in w2.report.trial.arms]==[3,1,3]
    @test T.modifier_search(wire(w1.menu),lineage,state(offered),offered,Set(),w2.scope,[]).status==:no_independent_target
    @test T.modifier_search(wire(w2.menu),lineage,state(offered),offered,Set(),w2.scope,["open"]).status==:open_receipts
    @test T.modifier_search(wire(w2.menu),lineage,state(offered),offered,Set([lineage.generator.definition]),
        w2.scope,[]).status==:invalid_parent
    original=deepcopy(records["w2"])
    report=records["w2"]["discovery"]["modifier"]
    report["price"]["lookup"]["allocated"]=-1
    @test_throws ErrorException stage(offered,2;save=false)
    report["price"]["lookup"]["allocated"]=0
    arm=report["trial"]["arms"][2]
    arm["elapsed_ns"]=-1
    @test_throws ErrorException stage(offered,2;save=false)
    arm["elapsed_ns"]=0
    arm["answer"]="forged"
    @test isempty(state(stage(offered,2;save=false)).active.claims)
    records["w2"]=deepcopy(original)
    records["w2"]["raw_cutoff"]="stale"
    @test isempty(state(stage(offered,2;save=false)).active.claims)
    records["w2"]=deepcopy(original)
    records["w2"]["source_sequence"]=6
    @test isempty(state(stage(offered,2;save=false)).active.claims)
    records["w2"]=original
    installed=stage(offered,2)
    @test state(installed).active.claims==[w1.report.id]
    @test stage(installed,2;save=false)==installed
    w3=window(installed,3)
    @test w3.report.status==:proposed && w3.report.evidence.next.body.steps==(:first,:only)
    calls(w)=[r for m in w.menu.methods for r in m.audit.execution.calls if r.mode==:modified]
    @test isempty(calls(w1)) && isempty(calls(w2))
    @test length(calls(w3))==2 && all(r->!r.edit.emit && length(r.inner)==1,calls(w3))
    second=stage(installed,3)
    w4=window(second,4)
    @test w4.report.status==:compared && [a.supplied for a in w4.report.trial.arms]==[1,0,1]
    @test [a.solves for a in w4.report.trial.arms]==[1,0,1]
    latest=Dict{String,String}(wire(stage(second,4)))
    w5=window(latest,5)
    @test w5.report.status==:no_extension
    @test state(latest).active.claims==[w1.report.id,w3.report.id]
    @test length(calls(w5))==2 && all(r->r.edit.emit && isempty(r.inner),calls(w5))
    @test all(m->m.audit.execution.solves==length(m.audit.execution.calls)-1,w5.menu.methods)
    ok=stage(latest,5)
    @test state(ok,Set(["b4-1"])).active.claims==[w1.report.id]
    @test state(ok,Set(["w2"])).active.claims==String[]
    retired=stage(ok,5;invalid=Set(["e1-1"]),sequence=27)
    @test state(retired)==state(fresh)
    @test length(last(receipts).results)==4
    if haskey(ENV,"TDDE_MODIFIER_CASE")
        T.atomic_json(ENV["TDDE_MODIFIER_CASE"],(;records,groups,receipts))
    end
end

@testset "从被采用的未分离证明学习返回，再沿用该分支生成投影与直接返回" begin
    T=TddESCat
    (;state,window,stage,records,groups,receipts,lineage,wire)=modifier_publication_fixture(2)
    ledger=Dict{String,String}()
    steps=(:unresolved,:first,:only)
    for n in 1:7
        w=window(ledger,n)
        a=w.report.active.program
        @test a.body.steps==steps[1:div(n-1,2)]
        @test T.modifier_inputs(w.menu,lineage.generator.definition;training=true)==
              T.modifier_inputs(wire(w.menu),lineage.generator.definition;training=true)
        @test w.report.status==(n==7 ? :no_extension : isodd(n) ? :proposed : :compared)
        if n==1
            @test w.report.evidence.next.body.steps==(:unresolved,)
            @test all(r->isempty(r.row.columns) && !r.trials[1].accepted && r.trials[2].accepted,
                w.report.evidence.roots)
        elseif n==2
            arms=w.report.trial.arms
            @test [r.solves for r in arms]==[1,0,1] && all(r->r.supplied==0,arms)
        elseif n==4 || n==6
            @test [v.supplied for v in w.report.trial.arms]==(n==4 ? [3,1,3] : [1,0,1])
        end
        for (p,m) in zip(w.menu.problems,w.menu.methods)
            @test p.status=="reuse_available" && last(m.audit.paths).accepted
            @test m.audit.execution.solves==(n<=2 ? 2 : n<=6 ? 1 : 0)
            if n>=3
                call=only(filter(c->c.answer==p.cover,m.audit.execution.calls))
                @test call.mode==:modified && call.edit.emit && isnothing(call.edit.retained)
                @test call.answer.unresolved==[only(p.strategies).event]
            end
        end
        ledger=stage(ledger,n)
    end
    @test state(ledger,Set(["w4"])).active.program.body.steps==(:unresolved,)
    @test state(ledger,Set(["w2"])).active.program.body.steps==()
    retired=stage(ledger,7;invalid=Set(["e1-1"]),sequence=37)
    @test isempty(state(retired).active.claims)
    @test length(last(receipts).results)==6
    if haskey(ENV,"TDDE_MODIFIER_CASE_V2")
        T.atomic_json(ENV["TDDE_MODIFIER_CASE_V2"],(;records,groups,receipts))
    end
end

@testset "实发前只复用读取依据仍有效的修改器，包含撤证后的否定判断" begin
    T=TddESCat
    (;window,stage,groups,wire)=modifier_publication_fixture(2)
    cache=T.ProjectionCache()
    function read(l,invalid=Set{String}();game="game")
        old=T.projection_modifier(nothing,l,groups,invalid,game)
        new=T.projection_modifier(cache,nothing,l,groups,invalid,game)
        @test old==new
        return new
    end
    ledger=Dict{String,String}()
    @test isnothing(read(ledger)) && isnothing(cache.entry)
    for n in 1:6
        window(ledger,n)
        previous=cache.entry
        ledger=stage(ledger,n)
        current=read(ledger)
        n<2 && continue
        @test (cache.entry===previous)==isodd(n)
        original=cache.entry
        empty!(current.claims)
        push!(current.ancestors,"detached")
        restored=read(ledger,Set(["unrelated"]))
        @test cache.entry===original && length(restored.claims)==div(n,2)
        @test isempty(restored.ancestors)
    end
    prior=cache.entry
    @test prior.active.program.body.steps==(:unresolved,:first,:only)
    @test isempty(prior.active.ancestors) && !isempty(prior.access.membership)
    @test read(ledger,Set(["w4"])).program.body.steps==(:unresolved,)
    @test cache.entry!==prior
    @test isnothing(read(ledger,Set(["w2"])))
    rejected=cache.entry
    @test isnothing(read(ledger,Set(["w2"]))) && cache.entry===rejected
    @test read(ledger).program==prior.active.program && cache.entry!==rejected
    @test read(ledger;game="second")==prior.active && cache.entry.game=="second"
    # Same count, different cells or membership. Never use just the
    # number of rows, the head epoch, or the final accepted evidence.
    id=last(prior.active.claims)
    for key in ("edit/"*id,"installed/"*id)
        changed=copy(ledger)
        cell=T.parse_json(changed[key])
        cell["status"]="withdrawn"
        changed[key]=T.JSON.json(cell)
        @test read(changed).program.body.steps==(:unresolved,:first)
        @test read(ledger)==prior.active
    end
    replaced=copy(ledger)
    replaced["installed/other"]=pop!(replaced,"installed/"*id)
    previous=cache.entry
    @test read(replaced)==prior.active && cache.entry!==previous
    @test read(merge(ledger,Dict("adopt/x"=>T.JSON.json((;status="withdrawn",sequence=1,id="x")))))==prior.active
    @test isnothing(cache.entry)
    @test read(ledger)==prior.active
    @test isnothing(read(Dict{String,String}())) && isnothing(cache.entry)
end

using Test,TddESCat

@testset "交叉比较保留真实主路、同一父本和独立临时解" begin
    T=TddESCat
    wire(x)=T.parse_json(T.JSON.json(x))
    grammar=(;version=1,programs=[(;op=:different,outer=:all,inner=:any)],sources=String[])
    method=(;status=:generated,method=grammar,definition=T.response_digest(grammar),lower=NamedTuple[])
    needs=[(;action=Dict("id"=>k)) for k in 1:4]
    rows(event,menu)=[(;event,menu,before="b-"*event,group="g-"*event,prior_group="p-"*event)]
    training=rows("a",[1,2])
    learned=T.discover_preservation(method,needs,training;method_pairs=true)
    previous=wire((;id="past",phase="settled",preservation_problems=[(;cohort="training",strategies=training)],
        discovery=(;learning="generated",methods=[(;cohort="training",learned.audit)])))
    lineage=T.original_lineage()
    generator=lineage.generator
    function sample(;prior=previous,steps=(),limit=10000,overlap=false,held=[1,2])
        active=T.modifier_basis(lineage,T.cover_modifier(steps),isempty(steps) ? String[] : ["parent"])
        next=T.cover_modifier((steps...,isempty(steps) ? :first : :only))
        claim="pending"
        basis=T.response_digest(active)
        pending=(;id=claim,basis,next,sequence=1,status=:comparison,reads=["proof"],
            groups=overlap ? ["p-b","p-c"] : ["p-c"])
        ledger=Dict("edit/"*claim=>T.JSON.json(pending))
        problems,methods=NamedTuple[],NamedTuple[]
        for (cohort,values) in [("b",held),("c",[1,3])]
            strategies=rows(cohort,values)
            f=T.discover_preservation(method,needs,strategies;previous=prior,cohort,max_work=limit,
                generator,method_pairs=true,trace_order=true,modifier=isempty(steps) ? nothing : active.program)
            push!(problems,(;cohort,needs,strategies,f.result...))
            push!(methods,(;cohort,f.audit))
        end
        menu=(;problems,methods)
        report=(;version=2,active,claim)
        factors=T.method_factors(menu,method,generator,report,ledger,Set();max_work=limit)
        @test_throws ErrorException T.method_factors(menu,method,generator,report,ledger,Set(["proof"]))
        @test_throws ErrorException T.method_factors(menu,method,generator,report,merge(ledger,Dict("installed/pending"=>"x")),Set())
        return (;menu,report,pending,factors,limit)
    end
    main=sample()
    audit=first(main.menu.methods).audit
    @test audit.primary==:learned_order
    @test audit.order_reference.paths==audit.rewrite.reference_paths
    @test audit.order_reference.elapsed_ns==audit.comparison[3].elapsed_ns
    @test audit.work<audit.order_reference.work
    @test :dependent in getproperty.(main.factors.observations,:reason)
    a=only(main.factors.experiments)
    @test a.cohort=="b" && a.order==audit.rewrite.order.definition
    @test a.standard.answer==a.reordered.answer==T.response_digest(first(main.menu.problems).cover)
    @test a.standard.work==audit.order_reference.work && a.reordered.work==audit.work
    @test a.standard.reads==audit.order_reference.reads && a.reordered.reads==audit.pairs.reads
    @test any(c->c.mode==:modified,a.reordered.execution.calls)
    @test all(c->c.mode!=:modified,audit.execution.calls)
    @test all(c->c.mode!=:modified,audit.order_reference.execution.calls)
    @test isempty(sample(;overlap=true).factors.experiments)
    first_only=sample(;prior=nothing)
    @test isnothing(only(first_only.factors.experiments).reordered)
    @test !hasproperty(first(first_only.menu.methods).audit,:order_reference)
    inherited=sample(;steps=(:first,))
    @test !isempty(inherited.factors.experiments)
    @test any(c->c.mode==:modified && c.edit.emit,only(inherited.factors.experiments).reordered.execution.calls)
    singleton=sample(;steps=(:first,),held=[1,2,3])
    @test isempty(singleton.factors.experiments)
    @test first(singleton.factors.observations).reason==:not_applicable
    @test any(c->c.mode==:modified,first(inherited.menu.methods).audit.order_reference.execution.calls)
    limited=sample(;limit=4)
    @test only(limited.factors.experiments).standard.status==:work_limit
    @test isnothing(only(limited.factors.experiments).standard.answer)
    @test_throws ErrorException T.discover_preservation(method,needs,training;trace_order=true)
    function competing(menu;invalid=Set(["revoked"]),reversed=false)
        active=main.report.active
        basis=T.response_digest(active)
        function candidate(id,operation,n;groups=String[],here=basis)
            p=(;id,basis=here,next=T.cover_modifier((operation,)),sequence=n,status=:comparison,
                reads=[id],groups)
            return "edit/"*id=>T.JSON.json(p)
        end
        claims=[candidate("earlier",:first,1;groups=["p-b","p-c"]),
            candidate("other",:first,2;here="other-parent"),candidate("revoked",:first,3),
            candidate("single",:only,4),candidate("first",:first,5),
            candidate("second",:first,6),candidate("never",:unresolved,7)]
        ledger=Dict(reversed ? reverse(claims) : claims)
        state=T.modifier_state(lineage,ledger,invalid)
        @test state.active==active
        scope=(;game="game",window="target",revision=false,cutoff="cut")
        args=(menu,lineage,state,ledger,invalid,scope,())
        old=T.modifier_search(args...)
        work=T.modifier_diagnosis(args...,(elapsed_ns=0,allocated=0);all_pending=true)
        @test old.status==:no_independent_target && old.claim=="earlier"
        @test work.status==:compared && work.trial.status==:reduced
        factors=T.method_factors(menu,method,generator,work,ledger,invalid;version=2)
        @test T.response_digest(work.candidates)==factors.observations
        @test length(unique((e.modifier,e.cohort) for e in factors.experiments))==length(factors.experiments)
        @test all(c->c.claim!="other" && c.claim!="revoked",work.candidates)
        record=wire((;game="game",id=scope.window,phase=:settled,revision=false,frozen=false,raw_cutoff=scope.cutoff,
            source_sequence=10,cognition=(;open=[]),discovery=(;menu,modifier=work,factors,
                generator=(;active=T.lineage_material(lineage)))))
        event=wire((;version_refs=(;game="game"),event_id="next",sequence=11))
        registered=copy(ledger)
        results=NamedTuple[]
        T.publish_modifier!(registered,results,ledger,lineage,record,"window-record",event,invalid)
        @test only(results).id==work.claim && only(results).kind==:modifier_adoption
        @test setdiff(keys(registered),keys(ledger))==Set(["installed/"*work.claim])
        @test T.modifier_state(lineage,registered,invalid).active.claims==[work.claim]
        @test T.modifier_state(lineage,registered,union(invalid,[work.claim])).active==active
        @test T.modifier_state(lineage,registered,union(invalid,["earlier"])).active.claims==[work.claim]
        T.publish_modifier!(registered,results,ledger,lineage,record,"window-record",event,invalid)
        @test length(results)==1
        forged=deepcopy(record)
        popfirst!(forged["discovery"]["modifier"]["candidates"])
        blocked=copy(ledger)
        T.publish_modifier!(blocked,NamedTuple[],ledger,lineage,forged,"window-record",event,invalid)
        @test blocked==ledger
        return (;menu,ledger,invalid=sort!(collect(invalid)),report=work,factors,registered)
    end
    joined=competing(main.menu)
    @test joined.report.claim=="first" && length(joined.factors.experiments)==2
    @test getproperty.(joined.report.candidates,:claim)==["earlier","single","first","second","never"]
    @test all(r->r.reason==:same_execution && r.owner=="first",joined.report.candidates[4].calls)
    @test all(r->r.reason==:dependent,first(joined.report.candidates).calls)
    @test all(r->r.reason==:not_applicable,last(joined.report.candidates).calls)
    @test joined.report.candidates==competing(main.menu;reversed=true).report.candidates
    replaced=competing(main.menu;invalid=Set(["revoked","first"]))
    @test replaced.report.claim=="second" && length(replaced.factors.experiments)==2
    split=competing(sample(;held=[1,2,3]).menu)
    @test split.report.claim=="single" && getproperty.(split.factors.experiments,:cohort)==["b","c"]
    shared=competing(sample(;prior=nothing,held=[1,2,3]).menu)
    @test count(e->e.cohort=="b",shared.factors.experiments)==2
    @test length(shared.factors.experiments)==3
    haskey(ENV,"TDDE_MODIFIER_POOL") &&
        T.atomic_json(ENV["TDDE_MODIFIER_POOL"],[joined,replaced,split,shared])
    haskey(ENV,"TDDE_METHOD_FACTORS") &&
        T.atomic_json(ENV["TDDE_METHOD_FACTORS"],[main,first_only,inherited,limited,singleton])
end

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
    haskey(ENV,"TDDE_METHOD_FACTORS") &&
        T.atomic_json(ENV["TDDE_METHOD_FACTORS"],[main,first_only,inherited,limited,singleton])
end

using Test,TddESCat

@testset "按观测模板、非零见证和真实取值差异限制候选生成" begin
    T=TddESCat
    a=T.ColorCell[(0,0,0x01)]
    b=T.ColorCell[(0,0,0x02)]
    source(label,t)=(;template=t,parent=label,reads=["e"*label],observed_at="e"*label,port=1)
    language=Dict("B"=>source("B",copy(a)),"C"=>source("C",b),"A"=>source("A",a))
    fresh=T.ScalarFrontier()
    additions=T.additional_numeric_roles(fresh.role_language,language)
    @test sort!(collect(keys(additions)))==["A","C"]
    @test T.additional_numeric_roles(fresh.role_language,Dict(reverse(collect(language))))==additions
    @test length(language)==3 && additions["A"].reads==["eA"]
    merge!(fresh.role_language,additions)
    @test isempty(T.additional_numeric_roles(fresh.role_language,language))
    @test isempty(T.additional_numeric_roles(fresh.role_language,Dict("0"=>source("0",copy(a)))))
    @test_throws ErrorException T.additional_numeric_roles(fresh.role_language,Dict("A"=>source("A",b)))
    function sample!(f,event,n,y;missing=false)
        slots=missing ? Dict{String,Int}() : Dict("A"=>n,"C"=>n)
        state=(;features=merge(Dict("command"=>3,"value"=>1),slots),slots)
        T.observe_numeric!(f,event,1,y,state;guard_input=(instance="g",meters=()))
    end
    Base.ScopedValues.with(T.NUMERIC_RELEVANCE=>true,T.NUMERIC_GUARD_COVER=>true) do
        @test !T.needs_numeric_roles(fresh,language)
        @test T.needs_numeric_roles(fresh,Dict("D"=>source("D",T.ColorCell[(0,0,0x03)])))
        sample!(fresh,"missing",0,1;missing=true)
        sample!(fresh,"zero",0,1)
        sample!(fresh,"still",0,1)
        @test isempty(fresh.slots) && isempty(fresh.literals)
        @test all(t->isempty(t.ports),fresh.terms)
        @test fresh.rows["zero"].state.slots["A"]==0
        @test !haskey(fresh.rows["missing"].state.slots,"A")
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(fresh))))
        for f in (fresh,restored)
            sample!(f,"live",1,2)
            @test f.slots==["A","C"]
            @test f.literals==[("A",0),("A",1),("C",0),("C",1)]
            @test all(k->first(k) ∉ ("command","value"),f.literals)
            for name in f.slots
                @test count(t->name in t.ports,f.terms)==3
                answers=f.claims[(T.ScalarProgram(0,(name,)),())].answers
                @test answers["missing"]==:unresolved
                @test answers["zero"]==answers["live"]==:counterexample
            end
            sample!(f,"returned",0,1)
            @test length(f.literals)==4
        end
        @test fresh.work==restored.work && fresh.claims==restored.claims
        proof=T.ScalarFrontier()
        merge!(proof.role_language,additions)
        sample!(proof,"old",0,1)
        sample!(proof,"new",2,3)
        for role in ("A","C")
            key=(T.ScalarProgram(0),((role,0),))
            @test proof.claims[key].answers==Dict("old"=>:positive,"new"=>:outside)
            @test proof.claims[key].numeric_cover.negatives==["new"]
        end
    end
    legacy=T.ScalarFrontier()
    merge!(legacy.role_language,language)
    sample!(legacy,"zero",0,1)
    @test length(legacy.slots)==2 && !isempty(legacy.literals)
end

@testset "同一事件修订按列恢复首个异值，撤列与零读数严格分开" begin
    T=TddESCat
    # Independent definition. Read the original observations in their
    # order on every query without using the derived witness table.
    function expected!(conditions,events,rows,current)
        for (name,v) in sort!(collect(current);by=first)
            (name,v) in conditions && continue
            for e in events
                other=get(rows[e],name,nothing)
                (isnothing(other) || other==v) && continue
                (name,other) in conditions || push!(conditions,(name,other))
                push!(conditions,(name,v))
                break
            end
        end
    end
    function change!(f,ledger,id,features)
        previous=get(ledger.rows,id,nothing)
        isnothing(previous) && push!(f.order,id)
        ledger.rows[id]=features
        f.rows[id]=(;state=(;features))
        expected!(ledger.conditions,f.order,ledger.rows,features)
        T.extend_contrasting_literals!(f,features;corrected=!isnothing(previous),previous)
        @test f.literals==ledger.conditions
        # The first *other* value must survive even when a missing column
        # becomes readable before every old witness in the event order.
        columns=T.CONTRAST_INDEX[f].witnesses
        names=Set(name for e in f.order for name in keys(ledger.rows[e]))
        @test Set(keys(columns))==names
        for name in names
            choices=unique([ledger.rows[e][name] for e in f.order if haskey(ledger.rows[e],name)])
            @test columns[name]==(first(choices),choices[min(2,length(choices))])
        end
    end
    function row(x,i)
        features=Dict("invariant"=>-7,"z"=>mod(i,2))
        isnothing(x) || (features["a"]=x)
        features
    end
    cases=(nothing,-1,0,2)
    for base in Iterators.product(cases,cases,cases), at in eachindex(base)
        f=T.ScalarFrontier()
        ledger=(;rows=Dict{String,Dict{String,Int}}(),conditions=T.NumericAtom[])
        for (i,x) in pairs(base)
            change!(f,ledger,"e$i",row(x,i))
        end
        for x in cases
            change!(f,ledger,"e$at",row(x,at+1))
        end
        change!(f,ledger,"e$at",row(base[at],at))
        # A fresh owner has no derived table and must rebuild it exactly.
        fresh=T.refit_numeric_frontier(f)
        @test !haskey(T.CONTRAST_INDEX,fresh)
        change!(fresh,ledger,"e1",Dict("z"=>4,"a"=>0))
        change!(fresh,ledger,"e4",Dict("y"=>-9))
        change!(fresh,ledger,"e2",Dict("a"=>-4,"y"=>0))
        @test !haskey(f.rows,"e4")
    end
end

@testset "数值重拟合只重读发生变化的列，结论、证明与调度均等于逐行重建" begin
    T=TddESCat
    function timeline(use_delta)
        f=T.ScalarFrontier()
        for i in 0:4
            T.remember_term!(f,T.ScalarProgram(i);immediate=true)
        end
        run=use_delta ? T.RefitSingletons(f) : nothing
        trace=T.ExecutionTrace("","contrast",ReentrantLock(),"","",0,0,Dict(),Dict())
        history=Any[]
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace,T.NUMERIC_RELEVANCE=>true,
                T.NUMERIC_GUARD_COVER=>true) do
            for phase in 1:4, i in (4,1,3,2,5,6)
                features=Dict("constant-$k"=>0 for k in 1:16)
                if phase!=3 || i!=1
                    features["value"]=i
                end
                if phase>1
                    features["new"]=phase==2 ? 0 : i%2
                end
                state=(;features,slots=Dict{String,Int}())
                y=isodd(i) ? i : i+1
                T.observe_numeric!(f,"e$i",i,y,state;refit=run,reads=["p$phase","e$i"],
                    guard_input=(instance="w",meters=()))
                T.advance_numeric!(f,1)
                push!(history,(T.scalar_checkpoint(f).scoped_digest,copy(f.literals),copy(f.work)))
            end
        end
        (;f,history,trace.counters)
    end
    full=timeline(false)
    delta=timeline(true)
    @test full.history==delta.history
    @test full.f.claims==delta.f.claims
    @test full.f.rows==delta.f.rows
    @test full.f.terms==delta.f.terms
    @test full.f.grammar_revision==delta.f.grammar_revision
    @test delta.counters["contrast_rows_indexed"]==24
    @test full.counters["contrast_rows_indexed"]==6+18*6
    @test delta.counters["contrast_revision_columns"]>0
    @test delta.counters["contrast_revision_probes"]>0
    @test sum(delta.counters[k] for k in ("contrast_revision_fields","contrast_revision_probes",
        "contrast_fields_indexed"))<full.counters["contrast_fields_indexed"]
end

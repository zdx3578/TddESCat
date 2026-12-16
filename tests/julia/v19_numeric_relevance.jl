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

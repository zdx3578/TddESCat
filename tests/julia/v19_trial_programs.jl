using Test,TddESCat

@testset "历史试验按条件和可用公式合并，未知、越界与异源校准保持独立" begin
    T=TddESCat
    state(a,b)=(;features=merge(isnothing(a) ? Dict{String,Int}() : Dict("a"=>a),
        isnothing(b) ? Dict{String,Int}() : Dict("b"=>b)),slots=Dict("slot"=>3))
    compare(f)=begin
        cache=T.TrialProgramCache()
        for x in (0,2,3), upper in (nothing,0,3), a in (nothing,0,1), b in (nothing,0,1), instance in ("g","other")
            s=state(a,b)
            reference=T.numeric_consensus(T.numeric_successors(f,s,x;upper,instance))
            @test T.trial_consensus!(cache,f,s,x,upper,instance)===reference
        end
        @test length(cache)==1
    end
    compare(T.ScalarFrontier())
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        f=T.ScalarFrontier()
        function observe(frontier,e,x,y,a,b;inst="g")
            T.observe_numeric!(frontier,e,x,y,state(a,b);guard_input=(instance=inst,meters=()))
        end
        observe(f,"p",0,0,0,0)
        observe(f,"n",0,1,1,1)
        T.advance_numeric!(f,12)
        compare(f)
        snapshot=deepcopy(f)
        fork=T.refit_numeric_frontier(f)
        @test fork.claims==f.claims
        @test all(q->fork.claims[q].answers!==f.claims[q].answers,keys(f.claims))
        @test T.numeric_cover_domain(f,T.numeric_partition_batch())
        observe(fork,"extra",2,0,0,1;inst="other")
        @test !T.numeric_cover_domain(fork,T.numeric_partition_batch())
        observe(fork,"p",0,1,0,0)
        @test f.claims==snapshot.claims && f.rows==snapshot.rows && f.work==snapshot.work
        for ((term,guard),claim) in fork.claims, (e,status) in claim.answers
            @test T.numeric_verdict(term,guard,fork.rows[e])==status
        end
        compare(fork)
    end
    f=T.ScalarFrontier()
    f.order=["one"]
    f.rows["one"]=(guard_input=(instance="g",),)
    term=T.ScalarProgram(0)
    f.claims[(term,())]=(answers=Dict("one"=>:positive),)
    f.claims[(term,(("a",0),))]=(answers=Dict("one"=>:positive),cover_only=true,numeric_cover=(;))
    compare(f)
    @test isnothing(T.trial_consensus!(T.TrialProgramCache(),f,state(nothing,1),2,nothing,"g"))
    @test T.trial_consensus!(T.TrialProgramCache(),f,state(nothing,1),2,nothing,"other")==2
end

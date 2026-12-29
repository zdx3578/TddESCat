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
        @test any(c->!isnothing(get(c,:numeric_cover,nothing)),values(f.claims))
        trial(id,output)=(;sample=(event_id=id,),effects=output)
        backfill=Set(["align"])
        for pending in (trial("missing",nothing),trial("p",()),trial("align",()))
            withdraw=T.appending_numeric_row(f,pending,backfill)
            @test !withdraw
            @test T.refit_numeric_frontier(f;withdraw).claims==snapshot.claims
        end
        withdraw=T.appending_numeric_row(f,trial("extra",()),backfill)
        @test withdraw
        for y in (0,nothing), instance in ("g","other")
            prior=T.refit_numeric_frontier(f)
            early=T.refit_numeric_frontier(f;withdraw)
            @test collect(keys(early.claims))==collect(keys(prior.claims))
            for (k,c) in early.claims
                @test c==T.withdraw_numeric_cover(prior.claims[k])
                @test c.answers!==f.claims[k].answers
            end
            @test f.claims==snapshot.claims
            observe(early,"extra",2,y,0,1;inst=instance)
            observe(prior,"extra",2,y,0,1;inst=instance)
            @test collect(early.claims)==collect(prior.claims)
            @test early.work==prior.work && early.rows==prior.rows
            @test f.claims==snapshot.claims && f.rows==snapshot.rows && f.work==snapshot.work
        end
        # An interrupted private fork has no authority to change the issuer.
        failed=T.refit_numeric_frontier(f;withdraw)
        first(values(failed.claims)).answers["p"]=:counterexample
        @test_throws ArgumentError T.advance_numeric!(failed,-1)
        @test f.claims==snapshot.claims && f.rows==snapshot.rows && f.work==snapshot.work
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

@testset "同一历史的独立守卫、未知输入、反例及校准在所属范围内分别核实" begin
    T=TddESCat
    f=T.ScalarFrontier()
    f.order=["a","b"]
    f.rows["a"]=(;reads=["p","a"],guard_input=(instance="p",meters=()))
    f.rows["b"]=(;reads=["a","b"],guard_input=(instance="p",meters=()))
    shared=T.NumericHistory(Dict("a"=>:positive,"b"=>:unresolved),false)
    one,three=T.ScalarProgram(0),T.ScalarProgram(T.scalar_constant(3))
    f.claims[(one,())]=(;answers=copy(shared),contrast_only=2)
    f.claims[(one,(("x",1),))]=(;answers=copy(shared))
    f.claims[(three,(("y",2),))]=(;answers=copy(shared),cover_only=true,numeric_cover=(literals=(),))
    cache=T.TrialProgramCache()
    state=(features=Dict("y"=>2),slots=Dict{String,Int}())
    @test T.trial_consensus!(cache,f,state,2,nothing,"p")==3
    @test isnothing(T.trial_consensus!(cache,f,state,3,nothing,"p"))
    @test isnothing(T.trial_consensus!(cache,f,state,2,nothing,"other"))
    for x in (nothing,1,2,3), a in (nothing,0,1), b in (nothing,1,2), instance in ("p","other")
        features=Dict{String,Int}()
        isnothing(a) || (features["x"]=a)
        isnothing(b) || (features["y"]=b)
        s=(;features,state.slots)
        @test T.trial_consensus!(cache,f,s,x,nothing,instance)===
            T.numeric_consensus(T.numeric_successors(f,s,x;instance))
    end
    answers=f.claims[(one,())].answers
    peer=f.claims[(three,(("y",2),))].answers
    blocks=T.NumericReadBlocks()
    @test T.numeric_read_prefix!(blocks,f,answers,false)==("p","a")
    @test T.numeric_read_prefix!(blocks,f,peer,true)==("p","a","b")
    @test length(blocks.omissions)==1
    answers["b"]=:positive
    @test T.numeric_read_prefix!(blocks,f,answers,false)==("p","a","b")
    @test T.numeric_read_prefix!(blocks,f,peer,false)==("p","a")
    peer["b"]=:counterexample
    @test isnothing(T.trial_consensus!(T.TrialProgramCache(),f,state,2,nothing,"p"))
    @test !T.valid_numeric_claim(f,f.claims[(three,(("y",2),))])
end

@testset "试验索引沿用首个有效程序次序，拒绝缺行、反证和已撤回的证明" begin
    T=TddESCat
    for backwards in (false,true), phase in (:active,:withdrawn,:missing,:counterexample)
        f=T.ScalarFrontier()
        f.order=["p","q"]
        shared=T.NumericHistory(Dict("p"=>:positive,"q"=>:outside),false)
        live=phase==:withdrawn ? nothing : (;receipt=["p"])
        ids=backwards ? (19:-1:1) : (1:19)
        for i in ids
            term=T.ScalarProgram(big(2)^74+i,ntuple(string,mod(i,4)))
            answers=copy(shared)
            if isodd(i)
                phase==:missing && delete!(answers,"q")
                phase==:counterexample && (answers["q"]=:counterexample)
            end
            guard=(("a",mod(i,3)),)
            f.claims[term,guard]=(;answers,cover_only=true,numeric_cover=live)
            f.claims[term,()]=(;answers=Dict("p"=>:positive,"q"=>:unresolved),contrast_only=mod(i,5))
            f.claims[term,(("b",0),("a",1))]=(;answers=copy(shared),custom="source")
        end
        expected=collect(T.numeric_claims(f))
        terms=unique([key[1] for (key,_) in expected])
        groups=Dict{Tuple{Tuple,Bool},BitSet}()
        blocks=Dict{Int,BitSet}()
        for ((term,guard),claim) in expected
            id=findfirst(isequal(term),terms)
            push!(get!(BitSet,groups,(guard,get(claim,:cover_only,false))),id)
            isempty(guard) && push!(get!(BitSet,blocks,claim.contrast_only),id)
        end
        index=T.TrialProgramIndex(f)
        @test index.programs==terms
        @test index.guards==[(guard,restricted,group) for ((guard,restricted),group) in groups]
        @test index.contrast==blocks
        @test shared["q"]==:outside
    end
end

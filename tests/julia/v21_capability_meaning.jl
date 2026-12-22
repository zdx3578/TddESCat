using Test,TddESCat

@testset "Only the required meaning may deliver a bound count" begin
    T=TddESCat
    book=T.ComputeCapabilities()
    M=T.CapabilityMeaning
    counting=T.LITERAL_MEANING
    uses=Symbol[]
    function add(name,meaning)
        run=value->(push!(uses,name);value)
        T.register_capability!(book,name,:number,(:input,),run,isequal;meaning)
    end
    for k in fieldnames(M)
        add(k,M((f==k ? :other : getfield(counting,f) for f in fieldnames(M))...))
    end
    add(:unknown,nothing)
    add(:counts,counting)
    add(:other_counts,counting)
    T.register_capability!(book,:use_count,:score,(:number,),identity,isequal)
    req=(:number=>counting,)
    plan=T.resolve_capability(book,:score,(:input,);requirements=req)
    @test plan.ready && isempty(uses)
    @test getproperty.(plan.steps,:name)==[:counts,:use_count]
    @test T.execute_capability(plan,(;input=0))==0 && uses==[:counts]
    options=T.capability_derivations(plan)
    @test count(p->p.status==:incompatible,options)==fieldcount(M)+1
    @test isnothing(T.rebind_capability(plan,:number,:algebra,1))
    alternative=T.rebind_capability(plan,:number,:other_counts,1)
    @test T.execute_capability(alternative,(;input=4))==4 && uses==[:counts,:other_counts]
    T.withdraw_capability!(book,:counts,1)
    @test_throws ErrorException T.execute_capability(plan,(;input=1))
    @test uses==[:counts,:other_counts]
    T.withdraw_capability!(book,:other_counts,1)
    lost=T.resolve_capability(book,:score,(:input,);requirements=req)
    @test !lost.ready && lost.missing==[:number]
    @test_throws ArgumentError T.resolve_capability(book,:score,(:number,);requirements=req)
    @test_throws ArgumentError T.resolve_capability(book,:score,(:input,);requirements=(req...,req...))
end

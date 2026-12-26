module NativeGroundingTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function bind_cases(role)
    book=T.ComputeCapabilities()
    T.register_capability!(book,:bind,:answer,(:x,role),+, (z,x,y)->z==x+y)
    T.register_capability!(book,:cycle,role,(:answer,),identity,isequal)
    T.register_capability!(book,:act,role,(:x,),identity,isequal;effect=:dispatch)
    missing=T.resolve_capability(book,:answer,(:x,))
    @test !missing.ready && isempty(missing.steps)
    @test role in missing.missing
    @test Set(c.name for c in missing.frontier.catalogue)==Set((:bind,:cycle,:act))
    @test_throws ArgumentError T.execute_capability(missing,(;x=1))
    valid=T.resolve_capability(book,:answer,(:x,role))
    @test valid.ready && only(valid.steps).name==:bind
    @test T.execute_capability(valid,NamedTuple{(:x,role)}((4,5)))==9
    T.withdraw_capability!(book,:bind,1)
    @test_throws ErrorException T.execute_capability(valid,NamedTuple{(:x,role)}((4,5)))
    @test !T.resolve_capability(book,:answer,(:x,role)).ready
    @test T.resolve_capability(book,role,(role,)).ready
end

@testset "按当前角色实例化并保留缺口与自指" begin
    bind_cases(:old)
    N.with_backend(N.contract()) do
        w=N.CHANNEL[]
        n=w.kernel.sequence
        bind_cases(:a)
        @test w.kernel.sequence==n+2
        bind_cases(:b)
        @test w.kernel.sequence==n+2 && length(w.ledger.groundings)==2
        N.begin_dispatch!()
        @test isempty(w.ledger.groundings)
        # Reverse order forces all successive activations to be discovered
        # from the most recent fact. Do not recurse on the call stack.
        chain=T.ComputeCapabilities()
        for i in 1024:-1:1
            T.register_capability!(chain,Symbol(:p,i),Symbol(:f,i),(Symbol(:f,i-1),),identity,isequal)
        end
        plan=T.resolve_capability(chain,:f1024,(:f0,))
        @test plan.ready && length(plan.steps)==1024
        @test T.execute_capability(plan,(;f0=42))==42
        @test T.native_origin_route([1,0,1],true,1)==(true,:fewer_source_reads,1)
        @test T.native_origin_route([1,0,1],false,1)==(false,:observe_only,3)
        @test T.native_origin_route([0,0],true,1)==(false,:no_prior,2)
        @test_throws ErrorException T.native_origin_route([2,0,1],true,1)
        @test_throws ErrorException T.native_origin_route([0,-1],true,1)
        for file in ("v21_capability_selection.jl","v21_origin_derivations.jl","v21_origin_prices.jl")
            Base.include(Module(),joinpath(@__DIR__,file))
        end
        @test !isempty(w.ledger.origin_routes)
        N.begin_dispatch!()
        @test isempty(w.ledger.origin_routes) && isempty(w.ledger.groundings)
    end
end
end
